"""
Symbol Resolution Checker — AST-based scope analysis for LLM-generated Java method code.

Plugs into TwoPhaseGenerator._validate_code() as the final check, resolving every
name and method reference against an immutable ResolutionContext built from class-level
metadata. Unresolved symbols produce structured UnresolvedSymbolIssue objects with
specific corrective hints for the Phase-2 correction prompt.

See: .kiro/specs/symbol-resolution-checker/design.md
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------


def _pascal_case(name: str) -> str:
    """Convert a COBOL-style or camelCase name to PascalCase.

    Delegates to NamingUtils.to_pascal_case when available; falls back to a
    simple split-on-hyphens/underscores implementation.
    """
    try:
        from utils.naming_utils import NamingUtils
        return NamingUtils.to_pascal_case(name)
    except ImportError:
        pass
    # Fallback: strip leading digits, split on - and _, title-case each part
    clean = re.sub(r"^[0-9-]+", "", name)
    parts = re.split(r"[-_]", clean)
    return "".join(p.capitalize() for p in parts if p)


def _class_name_from_import(import_str: str) -> str:
    """Extract the simple class name from a Java import statement or FQN.

    Examples:
        'import java.util.List;'  -> 'List'
        'java.math.BigDecimal'    -> 'BigDecimal'
        'BigDecimal'              -> 'BigDecimal'
    """
    # Strip 'import ' prefix and trailing ';' / whitespace
    s = import_str.strip().rstrip(";")
    if s.startswith("import "):
        s = s[len("import ") :].strip()
    if s.startswith("static "):
        s = s[len("static ") :].strip()
    # Last dotted segment is the class name (or wildcard *)
    return s.rsplit(".", 1)[-1]


def _autowired_fields_from_blueprint(
    blueprint: Optional[Dict[str, Any]],
) -> List[Tuple[str, str]]:
    """Extract @Autowired field (name, type) pairs from a blueprint dict.

    Blueprint shape (from gate_b_deep_agent.py):
        blueprint['repositories'] -> [{'field_name': 'fooRepository',
                                        'class_name': 'FooRepository', ...}, ...]
        blueprint['injected_services'] -> [{'field_name': 'barService',
                                             'class_name': 'BarService', ...}, ...]
    """
    pairs: List[Tuple[str, str]] = []
    if not blueprint:
        return pairs

    for repo in blueprint.get("repositories", []):
        if isinstance(repo, dict):
            fname = repo.get("field_name") or repo.get("name", "")
            ftype = repo.get("class_name") or repo.get("type", "")
            if fname and ftype:
                pairs.append((fname, ftype))

    for svc in blueprint.get("injected_services", []):
        if isinstance(svc, dict):
            fname = svc.get("field_name") or svc.get("name", "")
            ftype = svc.get("class_name") or svc.get("type", "")
            if fname and ftype:
                pairs.append((fname, ftype))

    return pairs


# ---------------------------------------------------------------------------
# Config loaders
# ---------------------------------------------------------------------------


def _load_framework_contract() -> List[str]:
    """Load framework ctx methods from config/framework_contract.yaml.

    Falls back to a hardcoded default list on load failure (logs WARNING).
    R1.5, NFR-5: config-driven, no redeployment needed.
    """
    default = [
        "getSqlCode",
        "setSqlCode",
        "getCurrentDate",
        "setCurrentDate",
        "getCurrentTime",
        "setCurrentTime",
        "getSqlerrmc",
        "setSqlerrmc",
        "getReturnCode",
        "setReturnCode",
    ]
    try:
        import yaml

        cfg_path = Path(__file__).parent.parent / "config" / "framework_contract.yaml"
        with open(cfg_path) as f:
            data = yaml.safe_load(f)
        return list(data.get("framework_ctx_methods", default))
    except Exception as exc:
        logger.warning(
            "[SymRes] framework_contract.yaml load failed (%s); using hardcoded defaults",
            exc,
        )
        return default


def _load_stdlib_contract() -> Dict[str, FrozenSet[str]]:
    """Load stdlib type method allow-lists from config/stdlib_method_contract.yaml.

    R5.4: On failure, returns empty dict — stdlib types treated as unknown
    and method calls pass through unchecked (R5.5 degraded mode).
    """
    try:
        import yaml

        cfg_path = (
            Path(__file__).parent.parent / "config" / "stdlib_method_contract.yaml"
        )
        with open(cfg_path) as f:
            data = yaml.safe_load(f)
        return {k: frozenset(v) for k, v in data.items() if isinstance(v, list)}
    except Exception as exc:
        logger.warning(
            "[SymRes] stdlib_method_contract.yaml load failed (%s); R5.4 degraded — "
            "stdlib method calls will pass through unchecked",
            exc,
        )
        return {}


# ---------------------------------------------------------------------------
# Repository method discovery
# ---------------------------------------------------------------------------


def _discover_repository_methods(project_path: Any, repo_type: str) -> Set[str]:
    """Discover methods defined on a repository interface by parsing its .java file.

    Reuses logic from cics_fixers.CicsFixers._discover_repo_interface_methods
    when available. Always includes standard JPA/CrudRepository methods.
    Returns union of custom methods + JPA standard methods.
    """
    jpa_standard: Set[str] = {
        "findById",
        "findAll",
        "findAllById",
        "save",
        "saveAll",
        "saveAndFlush",
        "delete",
        "deleteById",
        "deleteAll",
        "deleteAllById",
        "count",
        "existsById",
        "flush",
        "getById",
        "getReferenceById",
    }

    # Try to reuse the cics_fixers discovery logic (it's an instance method,
    # so we instantiate a lightweight CicsFixers just for the call).
    try:
        from core.gate_c.cics_fixers import CicsFixers

        fixer = CicsFixers.__new__(CicsFixers)  # skip __init__
        custom = fixer._discover_repo_interface_methods(Path(str(project_path)), repo_type)
        return jpa_standard | set(custom or set())
    except Exception:
        pass

    # Fallback: scan for the .java file ourselves using the same regex approach
    repo_filename = f"{repo_type}.java"
    try:
        project = Path(str(project_path))
        for repo_file in project.rglob(repo_filename):
            if repo_file.exists():
                content = repo_file.read_text(errors="replace")
                for m in re.finditer(
                    r"(?:public\s+)?(?:\w+(?:<[^>]+>)?)\s+"
                    r"(find\w+|save\w+|delete\w+|count\w+|exists\w+|get\w+)\s*\(",
                    content,
                ):
                    jpa_standard.add(m.group(1))
                for m in re.finditer(r"(findBy\w+)\s*\(", content):
                    jpa_standard.add(m.group(1))
                break
    except Exception as exc:
        logger.warning("[SymRes] Could not scan repository %s: %s", repo_type, exc)

    return jpa_standard


# ---------------------------------------------------------------------------
# ResolutionContext — R1
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResolutionContext:
    """All symbols legitimately in scope for a generated service method.

    Deeply immutable: top-level fields frozen by dataclass; nested dicts
    wrapped in MappingProxyType; nested collections are frozensets.
    R1.3: modifications raise TypeError at runtime.
    """

    available_fields: MappingProxyType  # {'inventoryRepository': 'InventoryRepository', 'log': 'Logger'}
    method_params: MappingProxyType  # {'ctx': 'OrdinvProgramContext'}
    ctx_type: str  # 'OrdinvProgramContext'
    ctx_methods: FrozenSet[str]  # Getters/setters + framework methods
    known_types: FrozenSet[str]  # {'Inventory', 'CobolMath', 'BigDecimal', ...}
    static_members: MappingProxyType  # {'BigDecimal': frozenset({'ZERO', 'valueOf', ...}), ...}
    callee_services: MappingProxyType  # {'calcutilService': 'CalcutilService'}
    entity_methods: MappingProxyType  # {'Inventory': frozenset({'getProductId', ...})}
    repository_methods: MappingProxyType  # {'InventoryRepository': frozenset({'findById', ...})}
    stdlib_methods: MappingProxyType  # Loaded from stdlib_method_contract.yaml
    program_name: str

    @classmethod
    def from_service_config(
        cls,
        blueprint: Optional[Dict[str, Any]],
        registry: Optional[Any],  # GroundTruthRegistry
        available_repos: Set[str],
        callee_services: Optional[List[Dict]],
        entity_catalog: Optional[List[Dict]],
        imports: Optional[Set[str]],
        program_name: str,
        project_path: Optional[Any] = None,  # For repository interface discovery
    ) -> "ResolutionContext":
        """Factory: assemble from Service_Generator data.

        R1.1: Aggregates available_repos, @Autowired fields from blueprint,
              callee_services, entity_catalog, imports.
        R1.3: Returns deeply-immutable context (MappingProxyType + frozensets).
        R1.4: If registry is None, ctx_methods contains only framework methods,
              logs WARNING, caller should downgrade severity to 'warn'.
        R1.5: Framework methods loaded from config/framework_contract.yaml.
        R5.4: Stdlib methods loaded from config/stdlib_method_contract.yaml.
        """
        # --- 1. Load configs ---
        framework_methods = _load_framework_contract()
        stdlib = _load_stdlib_contract()

        # --- 2. available_fields ---
        fields: Dict[str, str] = dict(_autowired_fields_from_blueprint(blueprint))
        for repo_name in available_repos:
            repo_type = _pascal_case(repo_name)
            if not repo_type.endswith("Repository"):
                repo_type += "Repository"
            fields.setdefault(repo_name, repo_type)
        fields.setdefault("log", "Logger")

        # --- 3. method_params ---
        ctx_type = f"{_pascal_case(program_name)}ProgramContext"
        params: Dict[str, str] = {"ctx": ctx_type}

        # --- 4. ctx_methods ---
        ctx_methods_set: Set[str] = set(framework_methods)
        if registry is not None:
            # Prefer valid_methods attribute (current GroundTruthRegistry contract).
            # Fall back to composing from getters + setters if that attribute is absent.
            if hasattr(registry, "valid_methods"):
                ctx_methods_set.update(registry.valid_methods)
            elif hasattr(registry, "valid_getters") and hasattr(registry, "valid_setters"):
                ctx_methods_set.update(registry.valid_getters)
                ctx_methods_set.update(registry.valid_setters)
            else:
                logger.warning(
                    "[SymRes] Registry for %s has no valid_methods / valid_getters "
                    "/ valid_setters; ctx_methods will contain only framework methods",
                    program_name,
                )
        else:
            logger.warning(
                "[SymRes] Ground_Truth_Registry unavailable for %s; ctx_methods "
                "limited to framework methods. Caller should use severity='warn'.",
                program_name,
            )

        # --- 5. known_types ---
        known: Set[str] = set()
        if entity_catalog:
            for e in entity_catalog:
                ename = e.get("name") or e.get("entity_class")
                if ename:
                    known.add(ename)
        if imports:
            known.update(_class_name_from_import(i) for i in imports)
        known.add("CobolMath")  # Conversion-runtime type always available

        # --- 6. static_members ---
        statics: Dict[str, FrozenSet[str]] = {
            "BigDecimal": frozenset(
                {
                    "ZERO",
                    "ONE",
                    "TEN",
                    "valueOf",
                    "ROUND_HALF_UP",
                    "ROUND_HALF_EVEN",
                    "ROUND_DOWN",
                }
            ),
            "CobolMath": frozenset(
                {"round", "truncate", "add", "subtract", "multiply", "divide"}
            ),
            "Math": frozenset(
                {"abs", "min", "max", "floor", "ceil", "round", "sqrt", "pow"}
            ),
            "Collections": frozenset(
                {
                    "emptyList",
                    "emptyMap",
                    "emptySet",
                    "singletonList",
                    "unmodifiableList",
                    "unmodifiableMap",
                    "sort",
                }
            ),
            "Arrays": frozenset({"asList", "stream", "sort", "toString"}),
            "Objects": frozenset(
                {"requireNonNull", "isNull", "nonNull", "equals", "hash"}
            ),
            "Optional": frozenset({"of", "ofNullable", "empty"}),
            "List": frozenset({"of", "copyOf"}),
            "Map": frozenset({"of", "entry", "copyOf"}),
            "Set": frozenset({"of", "copyOf"}),
        }

        # --- 7. callee_services ---
        callees: Dict[str, str] = {}
        if callee_services:
            for svc in callee_services:
                field = svc.get("variable") or svc.get("field_name")
                type_name = svc.get("name") or svc.get("type_name")
                if field and type_name:
                    callees[field] = type_name

        # --- 8. entity_methods (derived from entity_catalog with Lombok handling) ---
        entity_map = _derive_entity_methods(entity_catalog)

        # --- 9. repository_methods (discovered from repository .java files) ---
        repo_map: Dict[str, FrozenSet[str]] = {}
        if project_path is not None:
            for repo_type in set(fields.values()):
                if repo_type.endswith("Repository"):
                    methods = _discover_repository_methods(project_path, repo_type)
                    if methods:
                        repo_map[repo_type] = frozenset(methods)

        # --- 10. Wrap in immutable views ---
        return cls(
            available_fields=MappingProxyType(fields),
            method_params=MappingProxyType(params),
            ctx_type=ctx_type,
            ctx_methods=frozenset(ctx_methods_set),
            known_types=frozenset(known),
            static_members=MappingProxyType(
                {k: frozenset(v) for k, v in statics.items()}
            ),
            callee_services=MappingProxyType(callees),
            entity_methods=MappingProxyType(entity_map),
            repository_methods=MappingProxyType(repo_map),
            stdlib_methods=MappingProxyType(stdlib),
            program_name=program_name,
        )


# ---------------------------------------------------------------------------
# entity_catalog shape investigation (Task 2.1.a)
# ---------------------------------------------------------------------------
# Two entity catalog shapes exist in the codebase:
#
# 1. Blueprint entities (BlueprintPlanner._create_entity_from_record):
#    {
#        "name": "EntityName",                  # PascalCase Java class name
#        "mapped_from_record": "COBOL-REC",
#        "fields": [
#            {
#                "name": "fieldName",            # camelCase Java field name
#                "type": "String",               # Java type
#                "cobol_name": "FIELD-NAME",
#                "cobol_type": "PIC X(10)",
#                "access_pattern": "getter_setter" | "computed" | "read_only",
#            },
#        ],
#        "boolean_methods": [{"name": "...", "field": "...", "values": [...]}],
#        "virtual_views": [...],
#        "is_persistent": bool,
#        "business_keys": [],
#        "registry_enhanced": bool,
#        "is_shared_copybook": bool,
#    }
#
# 2. Prompt-enrichment entity_field_catalog (build_entity_field_catalog in
#    gate_b_prompt_enrichment.py) — this is what ServiceGenerator receives
#    as the `entity_field_catalog` parameter:
#    {
#        "entity_class": "EntityName",          # NOTE: key is "entity_class", NOT "name"
#        "source": "file_section" | "sql",
#        "table_name": "ORDERS",                # SQL entities only
#        "fields": [
#            {
#                "name": "ORDER_ID",             # COBOL/SQL column name
#                "java_name": "orderId",         # camelCase Java field name
#                "java_type": "Long",            # Java type
#            },
#        ],
#    }
#
# Lombok status:
#   Neither shape includes a `lombok: bool` field or an `annotations` list.
#   Lombok is a PROJECT-LEVEL setting: generation_config.yaml → generation.use_lombok
#   (default: true). The entity template (entity.java.j2) conditionally adds
#   @Data based on this global flag. There is NO per-entity Lombok toggle.
#
# Decision (Task 2.1.a):
#   All entities treated as Lombok-annotated — derive getters/setters from fields
#   unconditionally. Risk: pass-through on non-Lombok entities (safe direction).
#   The project-level `use_lombok: true` default means virtually all generated
#   entities will have @Data. If use_lombok were false, the template generates
#   explicit getters/setters anyway, so deriving them here is still correct.
#
# Field name key varies by catalog shape:
#   - Blueprint entities: field["name"] (already camelCase)
#   - Prompt-enrichment catalog: field["java_name"] (camelCase), with field["name"]
#     being the COBOL/SQL column name
#   _derive_entity_methods handles both by checking "java_name" first, then "name".
#
# Entity name key varies by catalog shape:
#   - Blueprint entities: entity["name"]
#   - Prompt-enrichment catalog: entity["entity_class"]
#   _derive_entity_methods handles both by checking "name" first, then "entity_class".
# ---------------------------------------------------------------------------


def _derive_entity_methods(entity_catalog: Optional[List[Dict]]) -> Dict[str, FrozenSet[str]]:
    """Build {EntityName: {getX, setX, ...}} from catalog.

    Handles Lombok @Data: since the entity catalog does NOT carry per-entity
    Lombok metadata (see investigation above), getter/setter names are derived
    from field names unconditionally. All entities also get Object methods
    (equals, hashCode, toString).

    Supports both blueprint entity shape (field key "name") and prompt-enrichment
    entity_field_catalog shape (field key "java_name", entity key "entity_class").
    """
    result: Dict[str, FrozenSet[str]] = {}
    if not entity_catalog:
        return result

    object_methods = frozenset({"equals", "hashCode", "toString", "getClass"})

    for entity in entity_catalog:
        # Entity name: blueprint uses "name", prompt-enrichment uses "entity_class"
        name = entity.get("name") or entity.get("entity_class")
        if not name:
            continue
        methods: Set[str] = set(object_methods)

        # Add explicitly declared methods (blueprint entities may have these)
        for m in entity.get("methods", []):
            if isinstance(m, dict):
                mname = m.get("name")
                if mname:
                    methods.add(mname)
            elif isinstance(m, str):
                methods.add(m)

        # Add boolean methods from blueprint entities (level-88 conditions).
        # These names are already camelCase method names (e.g. "isActive")
        # produced by BlueprintPlanner from COBOL level-88 condition names.
        for bm in entity.get("boolean_methods", []):
            if isinstance(bm, dict):
                bm_name = bm.get("name")
                if bm_name:
                    methods.add(bm_name)

        # Derive getters/setters from fields (Lombok @Data assumption — see above)
        fields = entity.get("fields", [])
        field_count = 0
        for field in fields:
            if isinstance(field, dict):
                # Prompt-enrichment uses "java_name"; blueprint uses "name"
                fname = field.get("java_name") or field.get("name")
                ftype = field.get("java_type") or field.get("type") or ""
            elif isinstance(field, str):
                fname = field
                ftype = ""
            else:
                continue
            if not fname:
                continue
            field_count += 1
            pascal = fname[0].upper() + fname[1:]
            methods.add(f"get{pascal}")
            methods.add(f"set{pascal}")
            # Boolean isX convention
            if ftype in ("boolean", "Boolean"):
                methods.add(f"is{pascal}")

        derived_count = len(methods) - len(object_methods)
        if derived_count > 0:
            logger.info(
                "[SymRes] Entity '%s': deriving %d getter/setter methods from %d fields "
                "(Lombok assumption). Risk: non-standard accessors will pass through unchecked.",
                name,
                derived_count,
                field_count,
            )

        result[name] = frozenset(m for m in methods if m)

    return result


# ---------------------------------------------------------------------------
# Scope — R3: Block-scoped symbol table with push/pop
# ---------------------------------------------------------------------------


class Scope:
    """Block-scoped symbol table with push/pop for nested scopes.

    Tracks locally declared variables (name → type) with parent-chain lookup.
    Used by the AST walker to model Java block scoping: lambdas, catch clauses,
    for-each loops, and try-with-resources each push a child scope that is
    popped on block exit.

    R3.1: add_local() registers variables with their declared type.
    R3.2: push() creates a child scope for nested blocks.
    R3.3: pop() exits the current block; inner locals drop out of visibility.
    R3.4: First-declaration-wins — reassignment keeps the originally declared type.
    """

    def __init__(self, parent: Optional["Scope"] = None):
        self.parent = parent
        self.locals: Dict[str, str] = {}

    def add_local(self, name: str, type_name: str) -> None:
        """Register a local variable. First declaration wins (R3.4).

        If *name* is already declared in this scope, the call is a no-op —
        Java assignments cannot change the declared type of a variable.
        """
        if name not in self.locals:
            self.locals[name] = type_name

    def resolves(self, name: str) -> bool:
        """Check whether *name* is visible in this scope or any ancestor."""
        if name in self.locals:
            return True
        return self.parent.resolves(name) if self.parent else False

    def get_type(self, name: str) -> Optional[str]:
        """Return the declared type of *name*, walking up the parent chain.

        Returns None if the name is not found in any enclosing scope.
        Used by R5.4 limited type inference to validate method calls on
        typed locals.
        """
        if name in self.locals:
            return self.locals[name]
        return self.parent.get_type(name) if self.parent else None

    def push(self) -> "Scope":
        """Enter a nested block scope (R3.2).

        Returns a new child Scope whose parent is *self*.
        """
        return Scope(parent=self)

    def pop(self) -> "Scope":
        """Exit the current block scope (R3.3).

        Returns the parent scope. If already at root, returns self
        (defensive — callers should not pop past root).
        """
        return self.parent if self.parent else self


# ---------------------------------------------------------------------------
# UnresolvedSymbolIssue — R4.2, R6.6
# ---------------------------------------------------------------------------


@dataclass
class UnresolvedSymbolIssue:
    """A symbol reference that could not be resolved against any known scope.

    Produced by SymbolResolutionChecker when a name or method call in the
    generated Java code does not match any entry in the ResolutionContext,
    local scope, or standard-classes allowlist.

    Fields:
        symbol:           The unresolved identifier (e.g. 'inventoryRepository'
                          or 'ctx.getNonExistent').
        kind:             Classification — one of 'field_or_variable',
                          'ctx_method', 'static_member', 'callee_service',
                          'entity_method', 'repository_method'.
        line:             1-based line number in the original method code
                          (None if location unavailable).
        column:           0-based column offset (None if unavailable).
        scopes_searched:  Human-readable list of scopes that were checked
                          (e.g. ['class_fields', 'params', 'locals']).
        hint:             Multi-line corrective hint including scopes searched
                          and closest-match suggestions (R6.6).
    """

    symbol: str
    kind: str
    line: Optional[int]
    column: Optional[int]
    scopes_searched: List[str]
    hint: str

    def to_validation_issue(self) -> Dict[str, Any]:
        """Convert to the dict format expected by _validate_code().

        The returned dict is compatible with the existing issue list that
        TwoPhaseGenerator._validate_code() accumulates and passes to
        _build_correction_prompt().
        """
        return {
            "type": "unresolved_symbol",
            "symbol": self.symbol,
            "kind": self.kind,
            "message": self.hint,
            "line": self.line,
        }


# ---------------------------------------------------------------------------
# SymbolResolutionChecker — R2, R4, R5
# ---------------------------------------------------------------------------

# AST backend note (Task 3.4 prerequisite):
# JavaAstService uses tree-sitter-java as its AST backend (with JavaParser as
# optional primary). The ParseResult dataclass provides structured extraction
# (fields, methods, invocations, local_vars, object_creations) but does NOT
# expose the raw tree-sitter tree needed for scope-aware walking. Therefore,
# _walk_ast() uses the ParseResult's structured data — local_vars for
# declarations, invocations for method calls — and supplements with direct
# tree-sitter parsing when available for scope-sensitive constructs (lambdas,
# catch, enhanced-for, try-with-resources).


class SymbolResolutionChecker:
    """AST-based symbol resolution for LLM-generated Java method code.

    Walks the parsed AST, tracking block-scoped locals via :class:`Scope`,
    and resolves every name reference and method invocation against the
    :class:`ResolutionContext`.  Unresolved symbols produce structured
    :class:`UnresolvedSymbolIssue` objects with corrective hints.

    Task 3.1: __init__ + _resolve_severity
    Task 3.2: _parse_method
    Task 3.3: check
    Task 3.4: _walk_ast (3.4.a–3.4.e)
    Task 3.5: _resolve_name
    Task 3.6: _resolve_method_call
    Task 3.7: _check_typed_method
    Task 3.8: _check_repository_method
    Task 3.9: _make_issue
    Task 3.10: filter_by_severity
    """

    # --- Task 3.1: Class-level constants ---

    _JAVA_KEYWORDS: FrozenSet[str] = frozenset({
        "this", "super", "null", "true", "false", "new",
        "void", "class", "interface", "enum", "extends", "implements",
        "return", "if", "else", "for", "while", "do", "switch", "case",
        "break", "continue", "try", "catch", "finally", "throw", "throws",
        "instanceof", "var",
    })

    # Pattern to detect full method signature vs body-only snippet (R2.3)
    _METHOD_SIGNATURE_PATTERN = re.compile(
        r"^\s*(?:@\w+(?:\([^)]*\))?\s+)*"           # annotations
        r"(?:public|private|protected|static|final|abstract|synchronized)\s+"
        r"(?:[\w<>\[\]]+\s+)?"                       # optional return type
        r"\w+\s*\("                                  # method name + open paren
    )

    # Spring Data derived-query prefixes (Task 3.8)
    _DERIVED_QUERY_PATTERN = re.compile(r"^(findBy|countBy|existsBy|deleteBy)[A-Z]")

    # --- Task 3.1: __init__ ---

    def __init__(self, ctx: ResolutionContext, severity: str = "warn"):
        self.ctx = ctx
        self.severity = self._resolve_severity(severity)
        self.parse_failure_count: int = 0
        self.check_duration_ms_samples: List[float] = []  # NFR-3 benchmarking
        # R4.3: Import _STANDARD_CLASSES as single source of truth
        try:
            from core.java_compilation_validator import _STANDARD_CLASSES
            self._standard_classes: FrozenSet[str] = frozenset(_STANDARD_CLASSES)
        except ImportError:
            logger.warning(
                "[SymRes] Could not import _STANDARD_CLASSES from "
                "java_compilation_validator; using empty set"
            )
            self._standard_classes = frozenset()
        # Task 8.1.a: Per-kind issue counter for metrics
        self._issues_by_kind: Dict[str, int] = {}

    # --- Task 3.1: _resolve_severity ---

    @staticmethod
    def _resolve_severity(configured: str) -> str:
        """R11.3, R11.4: env var override with invalid-value fallback.

        Precedence: env var > configured > default 'warn'.
        Invalid values fall through to the next level and log INFO.
        """
        import os

        valid = {"warn", "soft_fail", "hard_fail"}

        env_val = os.environ.get("SYMBOL_RESOLUTION_SEVERITY")
        if env_val:
            if env_val in valid:
                logger.info("[SymRes] severity from env var: %s", env_val)
                return env_val
            logger.info(
                "[SymRes] invalid env var value '%s'; falling back to config",
                env_val,
            )

        if configured in valid:
            return configured
        logger.info(
            "[SymRes] invalid configured severity '%s'; default='warn'", configured
        )
        return "warn"

    # --- Task 3.2: _parse_method ---

    def _parse_method(self, method_code: str):
        """R2.3: Detect full-method vs body-only snippet and wrap appropriately.

        Returns a tuple of (ParseResult, tree_sitter_root_node) on success,
        or None on parse failure.  The tree-sitter root is used by _walk_ast
        for scope-aware traversal.
        """
        stripped = method_code.strip()
        if not stripped:
            return None

        # Strip leading Javadoc (/** ... */) and line comments (// ...)
        # before pattern detection — the LLM frequently prefixes methods
        # with doc blocks that confuse the modifier-based regex.
        code_for_detection = self._strip_leading_comments(stripped)

        if self._METHOD_SIGNATURE_PATTERN.match(code_for_detection):
            # Full method declaration — wrap in synthetic class
            wrapped = f"class __SymResWrap {{\n{method_code}\n}}"
        else:
            # Body-only snippet — wrap in synthetic method inside synthetic class
            wrapped = (
                "class __SymResWrap {\n"
                "    void __synthetic() {\n"
                f"{method_code}\n"
                "    }\n"
                "}"
            )

        from core.java_ast_service import JavaAstService

        ast_svc = JavaAstService()
        try:
            result = ast_svc.parse(wrapped)
            if result.has_errors and not result.methods:
                return None
        except Exception:
            return None

        # Also parse with tree-sitter directly for scope-aware walking
        ts_root = self._parse_tree_sitter(wrapped)
        if ts_root is None and not result.methods:
            return None

        return (result, ts_root, wrapped)

    @staticmethod
    def _parse_tree_sitter(source: str):
        """Parse source with tree-sitter-java and return the root node.

        Returns None if tree-sitter is not available.
        Handles both old (2-arg) and new (1-arg) tree-sitter Language API.
        """
        try:
            import tree_sitter_java as _tsjava
            from tree_sitter import Language, Parser

            # Try new API first (single arg), fall back to old (two args)
            try:
                java_lang = Language(_tsjava.language())
            except TypeError:
                java_lang = Language(_tsjava.language(), "java")

            # Try new Parser(lang) API, fall back to Parser() + set_language
            try:
                parser = Parser(java_lang)
            except TypeError:
                parser = Parser()
                parser.set_language(java_lang)

            tree = parser.parse(source.encode("utf-8"))
            return tree.root_node
        except Exception:
            return None

    @staticmethod
    def _strip_leading_comments(code: str) -> str:
        """Strip leading ``/* ... */`` Javadoc blocks and ``//`` line comments.

        Used by ``_parse_method`` to detect whether the code starts with a
        method signature (modifier keyword) even when the LLM prefixes the
        output with a Javadoc block.
        """
        result = code
        changed = True
        while changed:
            changed = False
            # Strip leading /* ... */ blocks (including Javadoc /** ... */)
            stripped = re.sub(r"^\s*/\*[\s\S]*?\*/\s*", "", result)
            if stripped != result:
                result = stripped
                changed = True
            # Strip leading // line comments
            while result.lstrip().startswith("//"):
                result = result.lstrip()
                newline = result.find("\n")
                result = result[newline + 1:] if newline >= 0 else ""
                changed = True
        return result.lstrip()

    # --- Task 3.3: check ---

    def check(self, method_code: str) -> List[UnresolvedSymbolIssue]:
        """Parse method code and resolve all symbol references.

        R2.1: Uses JavaAstService for parsing.
        R2.2: On parse failure, increments parse_failure_count, returns [].
        R2.3: Wraps method code in synthetic class or method per shape detection.
        R2.4: Logs ERROR when parse_failure_count > 10.
        """
        import time

        t0 = time.perf_counter()

        try:
            parse_output = self._parse_method(method_code)
            if parse_output is None:
                self.parse_failure_count += 1
                level = (
                    logging.ERROR
                    if self.parse_failure_count > 10
                    else logging.WARNING
                )
                logger.log(
                    level,
                    "[SymRes] parse failure #%d in %s — emitting sentinel issue "
                    "so correction loop can regenerate",
                    self.parse_failure_count,
                    self.ctx.program_name,
                )
                # Return a sentinel issue instead of [].
                # Returning [] was interpreted as "code is clean" and shipped
                # broken code to Gate D. Now we force a regeneration.
                sentinel = UnresolvedSymbolIssue(
                    symbol="<unparseable>",
                    kind="parse_failure",
                    line=None,
                    column=None,
                    scopes_searched=[],
                    hint=(
                        "The previous output could not be parsed as valid Java. "
                        "Emit one complete, syntactically valid method. "
                        "Ensure all parentheses, braces, and semicolons balance. "
                        "Do not include markdown fences or commentary outside the method."
                    ),
                )
                self._issues_by_kind["parse_failure"] = (
                    self._issues_by_kind.get("parse_failure", 0) + 1
                )
                return [sentinel]

            parse_result, ts_root, wrapped_source = parse_output

            # Seed scope with class fields and method params
            scope = Scope()
            for name, type_name in self.ctx.available_fields.items():
                scope.add_local(name, type_name)
            for name, type_name in self.ctx.method_params.items():
                scope.add_local(name, type_name)

            issues = self._walk_ast(parse_result, ts_root, scope, wrapped_source)
            # Task 8.1.a: Accumulate per-kind issue counts for metrics
            for issue in issues:
                self._issues_by_kind[issue.kind] = (
                    self._issues_by_kind.get(issue.kind, 0) + 1
                )
            return issues
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            self.check_duration_ms_samples.append(elapsed_ms)

    # --- Task 3.4: _walk_ast with scope tracking and resolution ---

    def _walk_ast(
        self,
        parse_result,
        ts_root,
        scope: Scope,
        wrapped_source: str,
    ) -> List[UnresolvedSymbolIssue]:
        """R3, R4, R5: Walk AST tracking scope and checking references.

        Uses tree-sitter node tree when available for accurate scope tracking.
        Falls back to ParseResult structured data when tree-sitter is unavailable.

        Sub-tasks:
          3.4.a: Handle declaration nodes (local_variable_declaration → scope.add_local)
          3.4.b: Handle block-scope entry nodes (lambda, catch, enhanced-for, try-with-resources)
          3.4.c: Handle identifier-reference nodes (resolve names, skip declarations)
          3.4.d: Handle method invocation nodes (extract qualifier + method)
          3.4.e: Handle remaining node types (conservative pass-through)
        """
        issues: List[UnresolvedSymbolIssue] = []

        if ts_root is not None:
            # Walk the tree-sitter tree for full scope awareness
            self._walk_ts_node(ts_root, scope, issues, wrapped_source)
        else:
            # Fallback: use ParseResult structured data (no scope tracking)
            self._walk_parse_result(parse_result, scope, issues)

        return issues

    def _walk_ts_node(
        self,
        node,
        scope: Scope,
        issues: List[UnresolvedSymbolIssue],
        source: str,
    ) -> Scope:
        """Recursively walk a tree-sitter node, tracking scope and resolving symbols."""
        node_type = node.type

        # --- 3.4.a: Declaration nodes ---
        if node_type == "local_variable_declaration":
            self._handle_local_var_declaration(node, scope)
            # Still walk children for initializer expressions
            for child in node.children:
                if child.type == "variable_declarator":
                    # Walk the initializer (value) side, not the name side
                    value_node = child.child_by_field_name("value")
                    if value_node:
                        self._walk_ts_node(value_node, scope, issues, source)
            return scope

        # --- 3.4.b: Block-scope entry nodes ---
        if node_type == "lambda_expression":
            return self._handle_lambda(node, scope, issues, source)

        if node_type == "catch_clause":
            return self._handle_catch_clause(node, scope, issues, source)

        if node_type == "enhanced_for_statement":
            return self._handle_enhanced_for(node, scope, issues, source)

        if node_type == "try_with_resources_statement":
            return self._handle_try_with_resources(node, scope, issues, source)

        # --- 3.4.d: Method invocation nodes ---
        if node_type == "method_invocation":
            self._handle_method_invocation(node, scope, issues)
            # Walk argument children for nested references
            args_node = node.child_by_field_name("arguments")
            if args_node:
                for child in args_node.children:
                    self._walk_ts_node(child, scope, issues, source)
            # Walk the object side for chained calls
            obj_node = node.child_by_field_name("object")
            if obj_node and obj_node.type == "method_invocation":
                self._walk_ts_node(obj_node, scope, issues, source)
            return scope

        # --- 3.4.d: Method reference nodes (List::of) ---
        if node_type == "method_reference":
            self._handle_method_reference(node, scope, issues)
            return scope

        # --- 3.4.c: Identifier reference nodes ---
        if node_type == "identifier":
            self._handle_identifier(node, scope, issues)
            return scope

        # --- 3.4.e: Type reference nodes ---
        if node_type == "type_identifier":
            self._handle_type_identifier(node, scope, issues)
            return scope

        # --- 3.4.e: Cast expression ---
        if node_type == "cast_expression":
            type_node = node.child_by_field_name("type")
            if type_node:
                self._resolve_type_node(type_node, scope, issues)
            value_node = node.child_by_field_name("value")
            if value_node:
                self._walk_ts_node(value_node, scope, issues, source)
            return scope

        # --- 3.4.e: instanceof ---
        if node_type == "instanceof_expression":
            for child in node.children:
                self._walk_ts_node(child, scope, issues, source)
            return scope

        # --- 3.4.a: Skip method declaration names (not references) ---
        if node_type == "method_declaration":
            # Walk body but skip the method name itself
            body_node = node.child_by_field_name("body")
            params_node = node.child_by_field_name("parameters")
            if params_node:
                self._handle_formal_parameters(params_node, scope)
            if body_node:
                self._walk_ts_node(body_node, scope, issues, source)
            return scope

        # --- 3.4.e: Default — walk children ---
        if node_type not in (
            "program", "class_declaration", "class_body",
            "field_declaration", "block", "expression_statement",
            "return_statement", "if_statement", "while_statement",
            "for_statement", "do_statement", "switch_expression",
            "switch_block", "switch_block_statement_group",
            "switch_label", "parenthesized_expression",
            "assignment_expression", "binary_expression",
            "unary_expression", "ternary_expression",
            "update_expression", "array_access",
            "array_creation_expression", "array_initializer",
            "object_creation_expression", "argument_list",
            "variable_declarator", "try_statement",
            "finally_clause", "throw_statement",
            "explicit_constructor_invocation",
            "resource_specification", "resource",
            "dimensions_expr", "string_literal",
            "character_literal", "decimal_integer_literal",
            "decimal_floating_point_literal", "hex_integer_literal",
            "null_literal", "true", "false",
            "line_comment", "block_comment",
            "modifiers", "marker_annotation", "annotation",
            "formal_parameters", "formal_parameter",
            "spread_parameter", "constructor_declaration",
            "constructor_body", "class_literal",
            "field_access", "array_type", "generic_type",
            "type_arguments", "wildcard",
            "ERROR",
        ):
            logger.debug("[SymRes] unhandled node type: %s", node_type)

        # Skip recursion into nodes whose child identifiers are NOT variable
        # references — import paths, package names, scoped type qualifiers.
        if node_type in (
            "import_declaration", "package_declaration",
            "scoped_identifier",
        ):
            return scope

        for child in node.children:
            self._walk_ts_node(child, scope, issues, source)

        return scope

    # --- 3.4.a helpers: Declaration handling ---

    @staticmethod
    def _node_text(node) -> str:
        """Extract text from a tree-sitter node."""
        if node is None:
            return ""
        return node.text.decode("utf-8", errors="replace")

    def _handle_local_var_declaration(self, node, scope: Scope) -> None:
        """Extract variable name and type from local_variable_declaration, add to scope."""
        type_node = node.child_by_field_name("type")
        if type_node is None:
            return
        type_name = self._node_text(type_node)

        # Handle multiple declarators (e.g. `int a = 1, b = 2;`)
        for child in node.children:
            if child.type == "variable_declarator":
                name_node = child.child_by_field_name("name")
                if name_node:
                    var_name = self._node_text(name_node)
                    if var_name:
                        scope.add_local(var_name, type_name)

    def _handle_formal_parameters(self, params_node, scope: Scope) -> None:
        """Extract formal parameters from a method's parameter list and add to scope."""
        for child in params_node.children:
            if child.type == "formal_parameter":
                type_node = child.child_by_field_name("type")
                name_node = child.child_by_field_name("name")
                if type_node and name_node:
                    scope.add_local(
                        self._node_text(name_node),
                        self._node_text(type_node),
                    )
            elif child.type == "spread_parameter":
                # varargs: Type... name
                type_node = child.child_by_field_name("type")
                name_node = child.child_by_field_name("name")
                if name_node:
                    scope.add_local(
                        self._node_text(name_node),
                        self._node_text(type_node) if type_node else "Object[]",
                    )

    # --- 3.4.b helpers: Block-scope entry ---

    def _handle_lambda(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue], source: str,
    ) -> Scope:
        """Push scope for lambda, add parameters, walk body, pop scope."""
        inner = scope.push()

        # Lambda params can be: (Type x, Type y) or (x, y) or x
        params_node = node.child_by_field_name("parameters")
        if params_node:
            if params_node.type == "formal_parameters":
                self._handle_formal_parameters(params_node, inner)
            elif params_node.type == "inferred_parameters":
                # (x, y) — no type info, use 'var'
                for child in params_node.children:
                    if child.type == "identifier":
                        inner.add_local(self._node_text(child), "var")
            elif params_node.type == "identifier":
                # Single unparenthesized param: x -> ...
                inner.add_local(self._node_text(params_node), "var")

        body_node = node.child_by_field_name("body")
        if body_node:
            self._walk_ts_node(body_node, inner, issues, source)

        # Scope pops automatically — we don't modify the outer scope
        return scope

    def _handle_catch_clause(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue], source: str,
    ) -> Scope:
        """Push scope for catch clause, add exception variable, walk body, pop."""
        inner = scope.push()

        # catch (ExceptionType e) { ... }
        for child in node.children:
            if child.type == "catch_formal_parameter":
                # The catch parameter has a type and a name
                name_node = child.child_by_field_name("name")
                # Type may be a union type (Type1 | Type2)
                type_parts = []
                for tc in child.children:
                    if tc.type in ("type_identifier", "scoped_type_identifier"):
                        type_parts.append(self._node_text(tc))
                    elif tc.type == "catch_type":
                        type_parts.append(self._node_text(tc))
                type_name = "|".join(type_parts) if type_parts else "Exception"
                if name_node:
                    inner.add_local(self._node_text(name_node), type_name)

        body_node = node.child_by_field_name("body")
        if body_node:
            self._walk_ts_node(body_node, inner, issues, source)

        return scope

    def _handle_enhanced_for(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue], source: str,
    ) -> Scope:
        """Push scope for enhanced-for, add loop variable, walk body, pop."""
        inner = scope.push()

        # for (Type var : iterable) { ... }
        type_node = node.child_by_field_name("type")
        name_node = node.child_by_field_name("name")
        if type_node and name_node:
            inner.add_local(
                self._node_text(name_node),
                self._node_text(type_node),
            )

        # Walk the iterable expression (value) in the outer scope
        value_node = node.child_by_field_name("value")
        if value_node:
            self._walk_ts_node(value_node, scope, issues, source)

        body_node = node.child_by_field_name("body")
        if body_node:
            self._walk_ts_node(body_node, inner, issues, source)

        return scope

    def _handle_try_with_resources(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue], source: str,
    ) -> Scope:
        """Push scope for try-with-resources, add resource variables, walk body, pop."""
        inner = scope.push()

        # Extract resources from resource_specification
        for child in node.children:
            if child.type == "resource_specification":
                for res in child.children:
                    if res.type == "resource":
                        type_node = res.child_by_field_name("type")
                        name_node = res.child_by_field_name("name")
                        if type_node and name_node:
                            inner.add_local(
                                self._node_text(name_node),
                                self._node_text(type_node),
                            )
                        # Walk the initializer value
                        value_node = res.child_by_field_name("value")
                        if value_node:
                            self._walk_ts_node(value_node, inner, issues, source)

        body_node = node.child_by_field_name("body")
        if body_node:
            self._walk_ts_node(body_node, inner, issues, source)

        # Walk catch and finally clauses in the outer scope
        for child in node.children:
            if child.type in ("catch_clause", "finally_clause"):
                self._walk_ts_node(child, scope, issues, source)

        return scope

    # --- 3.4.c: Identifier reference handling ---

    def _handle_identifier(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue],
    ) -> None:
        """Resolve an identifier node — skip declarations, resolve references."""
        name = self._node_text(node)
        if not name:
            return

        # ── DEBUG INSTRUMENTATION for "Y" false positive ──
        # Remove after diagnosis. Logs the tree-sitter path that leaks
        # string literal content into identifier resolution.
        if name.startswith('"') or name.startswith("'") or name == '"Y"':
            parent = node.parent
            grandparent = parent.parent if parent else None
            logger.warning(
                "[SymRes DEBUG] identifier '%s' in %s: "
                "node.type=%s parent.type=%s grandparent.type=%s "
                "byte_range=%d-%d",
                name, self.ctx.program_name,
                node.type,
                parent.type if parent else "None",
                grandparent.type if grandparent else "None",
                node.start_byte, node.end_byte,
            )
        # ── END DEBUG INSTRUMENTATION ──

        # Skip: string literal content leaking through as identifier
        # (tree-sitter may expose inner tokens of string_literal nodes)
        if name.startswith('"') or name.startswith("'"):
            return

        parent = node.parent
        if parent is None:
            return

        # Skip: node is inside a string_literal, character_literal, or comment
        if parent.type in (
            "string_literal", "character_literal", "string_fragment",
            "line_comment", "block_comment",
        ):
            return

        # Skip: identifier is a variable declarator name (declaration, not reference)
        if parent.type == "variable_declarator":
            name_field = parent.child_by_field_name("name")
            if name_field and name_field.id == node.id:
                return

        # Skip: identifier is a method declaration name
        if parent.type == "method_declaration":
            name_field = parent.child_by_field_name("name")
            if name_field and name_field.id == node.id:
                return

        # Skip: identifier is a formal parameter name
        if parent.type in ("formal_parameter", "catch_formal_parameter", "spread_parameter"):
            name_field = parent.child_by_field_name("name")
            if name_field and name_field.id == node.id:
                return

        # Skip: identifier is the name field of a method invocation (handled by 3.4.d)
        if parent.type == "method_invocation":
            name_field = parent.child_by_field_name("name")
            if name_field and name_field.id == node.id:
                return

        # Skip: identifier is the object of a method invocation (qualifier)
        # — handled by _handle_method_invocation
        if parent.type == "method_invocation":
            obj_field = parent.child_by_field_name("object")
            if obj_field and obj_field.id == node.id:
                return

        # Skip: identifier is part of a field_access (member access like a.b)
        # Only the leftmost identifier needs resolution
        if parent.type == "field_access":
            field_node = parent.child_by_field_name("field")
            if field_node and field_node.id == node.id:
                # This is the .b part — skip, member access
                return

        # Skip: identifier is an enhanced-for loop variable name
        if parent.type == "enhanced_for_statement":
            name_field = parent.child_by_field_name("name")
            if name_field and name_field.id == node.id:
                return

        # Skip: identifier is a resource name in try-with-resources
        if parent.type == "resource":
            name_field = parent.child_by_field_name("name")
            if name_field and name_field.id == node.id:
                return

        # Skip: identifier is a lambda parameter
        if parent.type == "inferred_parameters":
            return
        if parent.type == "lambda_expression":
            params_field = parent.child_by_field_name("parameters")
            if params_field and params_field.id == node.id:
                return

        # Skip: identifier is a class name in class declaration
        if parent.type == "class_declaration":
            name_field = parent.child_by_field_name("name")
            if name_field and name_field.id == node.id:
                return

        # Skip: identifier is a field declaration name
        if parent.type == "field_declaration":
            return

        # Now resolve the identifier
        if not self._resolve_name(name, scope):
            line = node.start_point[0] + 1  # tree-sitter is 0-based
            col = node.start_point[1]
            issue = self._make_issue(
                symbol=name,
                kind="field_or_variable",
                line=line,
                column=col,
                scopes_searched=[
                    "java_keywords", "standard_classes", "locals",
                    "class_fields", "params", "known_types",
                    "static_members", "callee_services",
                ],
                valid_set=frozenset(self.ctx.available_fields.keys()),
            )
            issues.append(issue)

    def _handle_type_identifier(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue],
    ) -> None:
        """Resolve a type_identifier node — verify the type is known.

        Type identifiers appear in declarations, casts, instanceof, etc.
        We verify they resolve but don't flag them as field_or_variable issues.
        """
        name = self._node_text(node)
        if not name:
            return

        parent = node.parent
        # Skip synthetic wrapper class name
        if name == "__SymResWrap":
            return
        # Skip type identifiers in catch_formal_parameter (exception types are stdlib)
        if parent and parent.type == "catch_formal_parameter":
            return
        # Skip annotation type identifiers
        if parent and parent.type in ("marker_annotation", "annotation"):
            return

        # Type identifiers resolve against known_types, standard_classes, etc.
        if not self._resolve_name(name, scope):
            # Types that don't resolve are less critical — log at DEBUG
            logger.debug(
                "[SymRes] type '%s' not in known_types or standard_classes", name
            )

    def _resolve_type_node(
        self, type_node, scope: Scope, issues: List[UnresolvedSymbolIssue],
    ) -> None:
        """Resolve a type node (may be generic_type, array_type, or type_identifier)."""
        if type_node.type == "type_identifier":
            self._handle_type_identifier(type_node, scope, issues)
        elif type_node.type == "generic_type":
            # Resolve the base type
            for child in type_node.children:
                if child.type == "type_identifier":
                    self._handle_type_identifier(child, scope, issues)
                    break
        # array_type, primitive types — no resolution needed

    # --- 3.4.d: Method invocation handling ---

    def _handle_method_invocation(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue],
    ) -> None:
        """Extract qualifier and method name from method_invocation, resolve."""
        name_node = node.child_by_field_name("name")
        obj_node = node.child_by_field_name("object")

        if not name_node:
            return

        method_name = self._node_text(name_node)
        line = node.start_point[0] + 1
        col = node.start_point[1]

        if obj_node is None:
            # Unqualified call like foo() — treat as resolved (Phase 1 scope)
            logger.debug(
                "[SymRes] unqualified call %s() — treated as resolved", method_name
            )
            return

        # Extract qualifier text — handle chained calls by getting the leftmost
        qualifier = self._extract_qualifier(obj_node)
        if not qualifier:
            return

        issue = self._resolve_method_call(
            qualifier=qualifier,
            method=method_name,
            scope=scope,
            line=line,
            col=col,
        )
        if issue is not None:
            issues.append(issue)

    _LITERAL_QUALIFIER_NODE_TYPES: FrozenSet[str] = frozenset({
        "string_literal",
        "string_fragment",
        "character_literal",
        "decimal_integer_literal",
        "hex_integer_literal",
        "octal_integer_literal",
        "binary_integer_literal",
        "decimal_floating_point_literal",
        "hex_floating_point_literal",
        "true",
        "false",
        "null_literal",
    })

    def _extract_qualifier(self, obj_node) -> str:
        """Extract the leftmost qualifier from a potentially chained expression.

        For `a.b.c.method()`, the object node is `a.b.c` — we want `a`.
        For `a.method()`, the object node is `a` — we want `a`.
        For `method().chain()`, the object is a method_invocation — skip.
        """
        if obj_node.type in self._LITERAL_QUALIFIER_NODE_TYPES:
            return ""
        if obj_node.type == "identifier":
            return self._node_text(obj_node)
        if obj_node.type == "field_access":
            # Recurse to get the leftmost object
            inner_obj = obj_node.child_by_field_name("object")
            if inner_obj:
                return self._extract_qualifier(inner_obj)
        if obj_node.type == "this":
            return "this"
        if obj_node.type == "method_invocation":
            # Chained call like foo().bar() — the qualifier is a method result,
            # type inference not supported, pass through
            return ""
        if obj_node.type == "parenthesized_expression":
            return ""
        if obj_node.type == "object_creation_expression":
            return ""
        if obj_node.type == "cast_expression":
            return ""
        # type_identifier for static calls like BigDecimal.valueOf()
        if obj_node.type == "type_identifier":
            return self._node_text(obj_node)
        return self._node_text(obj_node)

    def _handle_method_reference(
        self, node, scope: Scope, issues: List[UnresolvedSymbolIssue],
    ) -> None:
        """Handle method reference like List::of — verify type resolves only.

        R5: Conservative pass — verify the left-hand type resolves but do not
        verify the referenced method.
        """
        # Method reference: Type::method
        # In tree-sitter: first child is the type, :: separator, then method name
        children = [c for c in node.children if c.type not in ("::",)]
        if len(children) >= 1:
            type_node = children[0]
            type_name = self._node_text(type_node)
            if type_name and not self._resolve_name(type_name, scope):
                logger.debug(
                    "[SymRes] method reference type '%s' not resolved", type_name
                )
            else:
                logger.debug(
                    "[SymRes] method reference %s::... — type resolved, "
                    "method not verified (conservative pass)",
                    type_name,
                )

    # --- 3.4.e: Fallback for ParseResult-only path ---

    def _walk_parse_result(
        self,
        parse_result,
        scope: Scope,
        issues: List[UnresolvedSymbolIssue],
    ) -> None:
        """Fallback walker using ParseResult structured data (no tree-sitter).

        Less accurate — no scope tracking for lambdas/catch/for-each.
        Uses local_vars for declarations and invocations for method calls.
        """
        # Add local variables to scope
        for lv in parse_result.local_vars:
            scope.add_local(lv.var_name, lv.type_name)

        # Check method invocations
        for inv in parse_result.invocations:
            qualifier = inv.object_name
            method = inv.method_name

            if not qualifier:
                # Unqualified call — pass
                logger.debug(
                    "[SymRes] unqualified call %s() — treated as resolved", method
                )
                continue

            issue = self._resolve_method_call(
                qualifier=qualifier,
                method=method,
                scope=scope,
                line=None,
                col=None,
            )
            if issue is not None:
                issues.append(issue)

    # --- Task 3.5: _resolve_name ---

    # Common Java package-root identifiers that should never be flagged.
    # These appear as the leftmost segment of fully-qualified names
    # (e.g. java.util.List, javax.persistence.Entity, org.springframework...).
    _JAVA_PACKAGE_ROOTS: FrozenSet[str] = frozenset({
        "java", "javax", "org", "com", "io", "net",
    })

    def _resolve_name(self, name: str, scope: Scope) -> bool:
        """R4.1, R4.3, R4.4: Check if name resolves in any scope.

        Resolution chain:
          1. Java keywords (this, super, null, true, false, new, ...)
          2. Java package roots (java, javax, org, com, ...)
          3. _STANDARD_CLASSES (single source of truth from java_compilation_validator)
          4. Scope locals (accumulated via _walk_ast)
          5. available_fields (class-level @Autowired fields)
          6. method_params (ctx, etc.)
          7. known_types (entities, imported types)
          8. static_members keys (BigDecimal, CobolMath, etc.)
          9. callee_services (injected service fields)
        """
        if name in self._JAVA_KEYWORDS:
            return True
        if name in self._JAVA_PACKAGE_ROOTS:
            return True
        if name in self._standard_classes:
            return True  # R4.3: allowlist trumps imports
        if scope.resolves(name):
            return True
        if name in self.ctx.available_fields:
            return True
        if name in self.ctx.method_params:
            return True
        if name in self.ctx.known_types:
            return True
        if name in self.ctx.static_members:
            return True
        if name in self.ctx.callee_services:
            return True
        return False

    # --- Task 3.6: _resolve_method_call ---

    def _resolve_method_call(
        self,
        qualifier: str,
        method: str,
        scope: Scope,
        line: Optional[int] = None,
        col: Optional[int] = None,
    ) -> Optional[UnresolvedSymbolIssue]:
        """R5.1-R5.6: Check method invocation against known contracts.

        Resolution order:
          Branch 1: ctx/this → verify against ctx_methods
          Branch 2: static member → verify against static_members
          Branch 3: stdlib static → pass
          Branch 4: callee service → pass
          Branch 5: typed local → _check_typed_method (R5.4)
          Branch 6: class field with known type → _check_repository_method or pass
          Branch 7: qualifier resolves elsewhere → pass with DEBUG log (R5.5)
          Branch 8: qualifier unresolved → field_or_variable issue
        """
        # Branch 1: ctx / this
        if qualifier in ("ctx", "this"):
            if method in self.ctx.ctx_methods:
                return None
            return self._make_issue(
                symbol=f"{qualifier}.{method}",
                kind="ctx_method",
                line=line,
                column=col,
                scopes_searched=["ctx_methods"],
                valid_set=self.ctx.ctx_methods,
            )

        # Branch 2: project static member
        if qualifier in self.ctx.static_members:
            if method in self.ctx.static_members[qualifier]:
                return None
            return self._make_issue(
                symbol=f"{qualifier}.{method}",
                kind="static_member",
                line=line,
                column=col,
                scopes_searched=[f"static_members[{qualifier}]"],
                valid_set=self.ctx.static_members[qualifier],
            )

        # Branch 3: stdlib static — known type, method not verified here
        if qualifier in self._standard_classes:
            return None

        # Branch 4: callee service
        if qualifier in self.ctx.callee_services:
            return None

        # Branch 5: typed local or lambda param — R5.4
        local_type = scope.get_type(qualifier)
        if local_type:
            return self._check_typed_method(
                local_type, method, qualifier, line, col
            )

        # Branch 6: class field with known type (repository-aware path)
        if qualifier in self.ctx.available_fields:
            field_type = self.ctx.available_fields[qualifier]
            if field_type.endswith("Repository"):
                return self._check_repository_method(
                    field_type, method, qualifier, line, col
                )
            # Non-repo field — type known but method set not catalogued
            logger.debug(
                "[SymRes] field %s: %s — method %s not validated (R5.5)",
                qualifier,
                field_type,
                method,
            )
            return None

        # Branch 7: qualifier resolves somewhere (imports, known types) — pass
        if self._resolve_name(qualifier, scope):
            logger.debug(
                "[SymRes] qualifier %s resolved; method %s not verified (R5.5)",
                qualifier,
                method,
            )
            return None

        # Branch 8: qualifier unresolved — report
        return self._make_issue(
            symbol=qualifier,
            kind="field_or_variable",
            line=line,
            column=col,
            scopes_searched=[
                "class_fields", "params", "locals", "known_types",
            ],
            valid_set=frozenset(self.ctx.available_fields.keys()),
        )

    # --- Task 3.7: _check_typed_method ---

    def _check_typed_method(
        self,
        local_type: str,
        method: str,
        qualifier: str,
        line: Optional[int],
        col: Optional[int],
    ) -> Optional[UnresolvedSymbolIssue]:
        """R5.4: Verify method against inferred generic or entity type.

        Checks:
          1. stdlib_methods contract for Optional/List/Set/Map/Stream
          2. entity_methods for entity types
          3. repository_methods for repository types
          4. Pass through for unknown types (R5.5)
        """
        # Strip generic parameters: Optional<Foo> → Optional, List<Bar> → List
        base_type = local_type.split("<")[0].strip()
        # Also strip array brackets: String[] → String
        base_type = base_type.rstrip("[]").strip()

        # 1. Stdlib types loaded from config
        if base_type in self.ctx.stdlib_methods:
            if method in self.ctx.stdlib_methods[base_type]:
                return None
            # Fall through: method might be on a subtype; be conservative
            return None

        # 2. Entity type
        if base_type in self.ctx.entity_methods:
            if method in self.ctx.entity_methods[base_type]:
                return None
            return self._make_issue(
                symbol=f"{qualifier}.{method}",
                kind="entity_method",
                line=line,
                column=col,
                scopes_searched=[f"entity_methods[{base_type}]"],
                valid_set=self.ctx.entity_methods[base_type],
            )

        # 3. Repository type as local (rare but possible) — delegate to
        # _check_repository_method which also handles derived-query patterns
        if base_type in self.ctx.repository_methods or base_type.endswith("Repository"):
            return self._check_repository_method(
                base_type, method, qualifier, line, col
            )

        # 4. Unknown type — R5.5 pass through
        return None

    # --- Task 3.8: _check_repository_method ---

    def _check_repository_method(
        self,
        repo_type: str,
        method: str,
        qualifier: str,
        line: Optional[int],
        col: Optional[int],
    ) -> Optional[UnresolvedSymbolIssue]:
        """Validate method against discovered repository interface contract.

        Catches LLM hallucinations like orderRepository.findByNonExistentField().
        Passes Spring Data derived-query patterns (findByX, countByX, etc.)
        with a DEBUG log since we can't verify the field names.
        """
        valid_methods = self.ctx.repository_methods.get(repo_type)
        if valid_methods is None:
            # Repository not discovered (e.g. not yet generated) — conservative pass
            return None

        if method in valid_methods:
            return None

        # Spring Data derived-query methods: findByX, countByX, existsByX, deleteByX
        if self._DERIVED_QUERY_PATTERN.match(method):
            logger.debug(
                "[SymRes] %s.%s matches derived-query pattern; not verified",
                qualifier,
                method,
            )
            return None

        return self._make_issue(
            symbol=f"{qualifier}.{method}",
            kind="repository_method",
            line=line,
            column=col,
            scopes_searched=[f"repository_methods[{repo_type}]"],
            valid_set=valid_methods,
        )

    # --- Task 3.9: _make_issue ---

    def _make_issue(
        self,
        symbol: str,
        kind: str,
        line: Optional[int],
        column: Optional[int],
        scopes_searched: List[str],
        valid_set: FrozenSet[str],
    ) -> UnresolvedSymbolIssue:
        """R6: Generate hint using reused find_similar_identifiers.

        Calls the module-level find_similar_identifiers from ground_truth_registry
        (R6.1 refactored function) and formats a multi-line hint with scopes
        searched and closest matches.
        """
        from core.ground_truth_registry import find_similar_identifiers

        # Strip qualifier for method names when computing similarity
        query = symbol.split(".")[-1] if "." in symbol else symbol

        suggestions = find_similar_identifiers(
            name=query,
            candidates=list(valid_set),
            max_results=5,
            min_similarity=0.5,
            length_proportional=True,
        )

        hint_lines = [
            f"Symbol '{symbol}' does not resolve.",
            f"  Scopes searched: {', '.join(scopes_searched)}",
        ]
        if suggestions:
            hint_lines.append(f"  Closest matches: {', '.join(suggestions)}")
        else:
            hint_lines.append(
                "  No close match found — remove the reference or use ctx."
            )

        return UnresolvedSymbolIssue(
            symbol=symbol,
            kind=kind,
            line=line,
            column=column,
            scopes_searched=scopes_searched,
            hint="\n".join(hint_lines),
        )

    # --- Task 3.10: filter_by_severity ---

    def filter_by_severity(
        self, issues: List[UnresolvedSymbolIssue],
    ) -> List[Dict[str, Any]]:
        """R11: Apply severity mode filtering.

        - warn: log all issues at WARNING, return empty list
        - soft_fail: return field_or_variable, ctx_method, repository_method,
          entity_method issues; log others at WARNING
        - hard_fail: return all issues

        parse_failure issues ALWAYS pass through regardless of severity —
        unparseable code must trigger regeneration.
        """
        if self.severity == "warn":
            result: List[Dict[str, Any]] = []
            for issue in issues:
                if issue.kind == "parse_failure":
                    # Always surface parse failures — broken code must be regenerated
                    result.append(issue.to_validation_issue())
                else:
                    logger.warning(
                        "[SymRes][%s] %s — %s",
                        issue.kind,
                        issue.symbol,
                        issue.hint.splitlines()[0],
                    )
            return result

        if self.severity == "soft_fail":
            _SOFT_FAIL_KINDS = {
                "field_or_variable",
                "ctx_method",
                "repository_method",
                "entity_method",
                "parse_failure",
            }
            result: List[Dict[str, Any]] = []
            for issue in issues:
                if issue.kind in _SOFT_FAIL_KINDS:
                    result.append(issue.to_validation_issue())
                else:
                    logger.warning(
                        "[SymRes][%s] %s (soft_fail: advisory)",
                        issue.kind,
                        issue.symbol,
                    )
            return result

        # hard_fail: return all issues
        return [issue.to_validation_issue() for issue in issues]

    # --- Task 8.1.a: get_metrics ---

    def get_metrics(self) -> Dict[str, Any]:
        """Return a read-only snapshot of checker metrics (R10.1).

        Returns:
            Dict with keys:
              - parse_failure_count: int
              - check_duration_ms_samples: list of float
              - issues_by_kind: dict mapping kind str to count int
        """
        return {
            "parse_failure_count": self.parse_failure_count,
            "check_duration_ms_samples": list(self.check_duration_ms_samples),
            "issues_by_kind": dict(getattr(self, "_issues_by_kind", {})),
        }
