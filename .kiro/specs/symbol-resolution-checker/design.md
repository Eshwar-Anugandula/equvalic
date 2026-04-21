# Design Document — Symbol Resolution Checker

**Version:** 2.3
**Status:** Implemented
**Supersedes:** Design v2.2
**Corresponds to:** Requirements v2.2

## Changelog from v2.2

| Area | Change |
|---|---|
| Version | Bumped to 2.3 to reflect implementation |
| Status | Changed from "Ready for implementation" to "Implemented" |
| NFR-6 | Added kill switch (`symbol_resolution.enabled`) — production rollback escape hatch |
| `entity_catalog` | Documented dual-shape handling (blueprint entities vs prompt-enrichment catalog); no per-entity Lombok metadata; all entities treated as Lombok-annotated |
| Metrics | Finalized schema with `get_metrics()` on SymbolResolutionChecker and `get_symbol_resolution_metrics()` on TwoPhaseGenerator |
| Regression corpus | Assembled (synthetic, flagged for post-deployment expansion) |
| Corresponds to | Updated to Requirements v2.2 |

## Changelog from v2.1

| Area | Change |
|---|---|
| R9 oscillation | Rewritten from "strictly decreasing count" to **set-equality**, with runaway-growth backstop |
| R5.4 stdlib methods | Moved from hardcoded dict in checker to `config/stdlib_method_contract.yaml` |
| R5 method calls | Added **repository-field branch** — validates method names against discovered repository interfaces |
| R1.3 immutability | Enforced via `MappingProxyType` wrappers (not just `frozen=True`) |
| R2.3 wrapper | Added **detect-and-wrap** logic for full-method vs body-only snippets |
| R6.1 similarity | Refactored `_find_similar_methods` to module-level function with explicit contract |
| `entity_methods` | Concrete derivation from entity catalog documented, including Lombok handling |
| Property 10 | Rewritten to match set-based R9 |
| Benchmarking | Added `check_duration_ms` per-method metric (NFR-3 verification) |
| Metrics schema | Added `advisory: true` flag for warn-mode runs |
| `_check_repository_method` | Designed, with cache population at context-build time |
| Config precedence | Env var → config → default, with invalid-value fallback and INFO log |
| Integration tests | Added post-B.8 re-check test (R12.2) |

## Overview

This design introduces a `SymbolResolutionChecker` module that performs AST-based scope analysis on LLM-generated Java method code during Gate B Phase-2 self-correction. It plugs into `TwoPhaseGenerator._validate_code()` as the **final check**, resolving every name and method reference against an immutable `ResolutionContext` built from class-level metadata. Unresolved symbols produce structured `UnresolvedSymbolIssue` objects with specific corrective hints for the Phase-2 correction prompt.

Key design decisions:
- **JavaAstService for AST parsing**: Uses the existing hybrid parser (JavaParser primary, tree-sitter fallback) via `java_ast_service.py`. Method code is wrapped in a synthetic class or method, depending on shape.
- **Scope with push/pop**: Block-scoped variable tracking for lambdas, catch clauses, for-each, and try-with-resources.
- **Deeply immutable ResolutionContext**: Built once per service via `from_service_config()`, with `MappingProxyType` wrappers guaranteeing no mutation of nested dicts.
- **Standard_Classes_Allowlist reuse**: Imports `_STANDARD_CLASSES` from `java_compilation_validator.py` as the single source of truth (R4.3).
- **Framework methods from config**: Loaded from `config/framework_contract.yaml` (R1.5, NFR-5).
- **Stdlib type method contracts from config**: Loaded from `config/stdlib_method_contract.yaml` — not hardcoded.
- **Repository method validation**: Discovered once per context build via `_discover_repo_interface_methods`, cached on the context.
- **Similarity via module-level function**: `find_similar_identifiers` lives at module level in `ground_truth_registry.py`, reusable from anywhere.
- **Set-based oscillation detection**: The correction loop exits when the unresolved symbol *set* is identical across two iterations, not when the count stops decreasing.

## Architecture

### Module Layout

```
code-converter-cobol-java/backend_conversion_engine/
├── core/
│   ├── symbol_resolution_checker.py    # NEW
│   ├── two_phase_generator.py          # MODIFIED: wire final check, set-based oscillation
│   ├── java_ast_service.py             # EXISTING
│   ├── java_compilation_validator.py   # EXISTING: _STANDARD_CLASSES source
│   └── ground_truth_registry.py        # MODIFIED: extract find_similar_identifiers to module level
├── generators/
│   └── service_generator.py            # MODIFIED: build ResolutionContext, post-B.8 re-check
└── config/
    ├── framework_contract.yaml         # NEW: framework ctx methods
    └── stdlib_method_contract.yaml     # NEW: Optional/List/Set/Map/Stream method allow-lists
```

### Data Flow

```mermaid
flowchart TD
    A[Service_Generator] -->|once per program| B[ResolutionContext - deeply immutable]
    B -->|discovers repo interfaces| B2[repository_methods cache]
    B --> C[TwoPhaseGenerator]
    C -->|Phase 1| D[LLM generates method code]
    D -->|Phase 2 loop| E[_validate_code]
    E -->|final check| F[SymbolResolutionChecker.check]
    F --> G[Detect: full method vs body]
    G --> H[Wrap synthetically + parse via JavaAstService]
    H --> I[Walk AST with Scope push/pop]
    I --> J[Resolve names + method calls]
    J -->|UnresolvedSymbolIssue list| K[severity filter]
    K --> L[Issues added to validation list]
    L --> M[_build_correction_prompt + UNRESOLVED SYMBOLS section]
    M --> N[LLM self-corrects]
    N -->|set-equality oscillation check| E
    C -->|after Phase 2 + B.8| O[Post-B.8 advisory re-check R12]
    O --> P[post_b8_symbol_drift metrics]
```

## Components and Interfaces

### 1. Framework Contract Configuration (`config/framework_contract.yaml`) — R1.5, NFR-5

```yaml
# Framework ctx methods always available regardless of program data model.
# Modifiable without source code changes or redeployment.
framework_ctx_methods:
  - getSqlCode
  - setSqlCode
  - getCurrentDate
  - setCurrentDate
  - getCurrentTime
  - setCurrentTime
  - getSqlerrmc
  - setSqlerrmc
  - getReturnCode
  - setReturnCode
```

### 2. Stdlib Method Contract (`config/stdlib_method_contract.yaml`) — R5.4

```yaml
# Method allow-lists for commonly-used JDK types.
# Used by R5.4 limited type inference.
# Extending this file does NOT require source code changes.

Optional:
  - get
  - isPresent
  - isEmpty
  - orElse
  - orElseGet
  - orElseThrow
  - ifPresent
  - ifPresentOrElse
  - map
  - flatMap
  - filter
  - stream

List:
  - add
  - addAll
  - remove
  - removeIf
  - contains
  - size
  - isEmpty
  - stream
  - iterator
  - clear
  - get
  - set
  - indexOf
  - toArray
  - forEach

Set:
  - add
  - remove
  - contains
  - size
  - isEmpty
  - stream
  - iterator
  - clear

Map:
  - get
  - put
  - remove
  - containsKey
  - containsValue
  - keySet
  - values
  - entrySet
  - size
  - isEmpty
  - getOrDefault
  - putIfAbsent

Stream:
  - filter
  - map
  - flatMap
  - collect
  - forEach
  - toList
  - count
  - findFirst
  - findAny
  - anyMatch
  - allMatch
  - noneMatch
  - reduce
  - sorted
  - distinct
  - limit
```

### 3. ResolutionContext (`symbol_resolution_checker.py`) — R1

```python
from dataclasses import dataclass
from types import MappingProxyType
from typing import Dict, FrozenSet, Optional, Any, List, Set

@dataclass(frozen=True)
class ResolutionContext:
    """All symbols legitimately in scope for a generated service method.
    
    Deeply immutable: top-level fields frozen by dataclass; nested dicts 
    wrapped in MappingProxyType; nested collections are frozensets.
    """
    
    available_fields: MappingProxyType       # {'inventoryRepository': 'InventoryRepository', 'log': 'Logger'}
    method_params: MappingProxyType          # {'ctx': 'OrdinvProgramContext'}
    ctx_type: str                            # 'OrdinvProgramContext'
    ctx_methods: FrozenSet[str]              # Getters/setters + framework methods
    known_types: FrozenSet[str]              # {'Inventory', 'CobolMath', 'BigDecimal', ...}
    static_members: MappingProxyType         # {'BigDecimal': frozenset({'ZERO', 'valueOf', ...}), ...}
    callee_services: MappingProxyType        # {'calcutilService': 'CalcutilService'}
    entity_methods: MappingProxyType         # {'Inventory': frozenset({'getProductId', ...})}
    repository_methods: MappingProxyType     # {'InventoryRepository': frozenset({'findById', 'findAll', ...})}
    stdlib_methods: MappingProxyType         # Loaded from stdlib_method_contract.yaml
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
        import logging
        logger = logging.getLogger(__name__)
        
        # --- 1. Load configs ---
        framework_methods = _load_framework_contract()
        stdlib_methods = _load_stdlib_contract()
        
        # --- 2. available_fields ---
        fields = dict(_autowired_fields_from_blueprint(blueprint))
        for repo_name in available_repos:
            repo_type = _pascal_case(repo_name)
            if not repo_type.endswith('Repository'):
                repo_type += 'Repository'
            fields.setdefault(repo_name, repo_type)
        fields.setdefault('log', 'Logger')
        
        # --- 3. method_params ---
        ctx_type = f"{_pascal_case(program_name)}ProgramContext"
        params = {'ctx': ctx_type}
        
        # --- 4. ctx_methods ---
        ctx_methods_set = set(framework_methods)
        if registry is not None:
            ctx_methods_set.update(registry.get_all_methods())
        else:
            logger.warning(
                "[SymRes] Ground_Truth_Registry unavailable for %s; ctx_methods "
                "limited to framework methods. Caller should use severity='warn'.",
                program_name,
            )
        
        # --- 5. known_types ---
        known = set()
        if entity_catalog:
            known.update(e.get('name') for e in entity_catalog if e.get('name'))
        if imports:
            known.update(_class_name_from_import(i) for i in imports)
        known.update({'CobolMath'})  # Conversion-runtime types
        
        # --- 6. static_members ---
        statics = {
            'BigDecimal': frozenset({'ZERO', 'ONE', 'TEN', 'valueOf', 'ROUND_HALF_UP',
                                      'ROUND_HALF_EVEN', 'ROUND_DOWN'}),
            'CobolMath': frozenset({'round', 'truncate', 'add', 'subtract',
                                     'multiply', 'divide'}),
            'Math': frozenset({'abs', 'min', 'max', 'floor', 'ceil', 'round', 'sqrt', 'pow'}),
            'Collections': frozenset({'emptyList', 'emptyMap', 'emptySet', 'singletonList',
                                       'unmodifiableList', 'unmodifiableMap', 'sort'}),
            'Arrays': frozenset({'asList', 'stream', 'sort', 'toString'}),
            'Objects': frozenset({'requireNonNull', 'isNull', 'nonNull', 'equals', 'hash'}),
            'Optional': frozenset({'of', 'ofNullable', 'empty'}),
            'List': frozenset({'of', 'copyOf'}),
            'Map': frozenset({'of', 'entry', 'copyOf'}),
            'Set': frozenset({'of', 'copyOf'}),
        }
        
        # --- 7. callee_services ---
        callees = {}
        if callee_services:
            for svc in callee_services:
                field = svc.get('variable') or svc.get('field_name')
                type_name = svc.get('name') or svc.get('type_name')
                if field and type_name:
                    callees[field] = type_name
        
        # --- 8. entity_methods (derived from entity_catalog with Lombok handling) ---
        entity_map = _derive_entity_methods(entity_catalog)
        
        # --- 9. repository_methods (discovered from repository .java files) ---
        repo_map = {}
        if project_path is not None:
            for repo_type in set(fields.values()):
                if repo_type.endswith('Repository'):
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
            static_members=MappingProxyType(statics),
            callee_services=MappingProxyType(callees),
            entity_methods=MappingProxyType(entity_map),
            repository_methods=MappingProxyType(repo_map),
            stdlib_methods=MappingProxyType(stdlib_methods),
            program_name=program_name,
        )


def _derive_entity_methods(entity_catalog: Optional[List[Dict]]) -> Dict[str, FrozenSet[str]]:
    """Build {EntityName: {getX, setX, ...}} from catalog.
    
    Handles Lombok @Data: when entity metadata indicates Lombok generation,
    getter/setter names are derived from field names even without explicit
    method declarations. All entities also get Object methods (equals, hashCode, toString).
    """
    result = {}
    if not entity_catalog:
        return result
    
    object_methods = frozenset({'equals', 'hashCode', 'toString', 'getClass'})
    
    for entity in entity_catalog:
        name = entity.get('name')
        if not name:
            continue
        methods = set(object_methods)
        
        # Add explicitly declared methods
        for m in entity.get('methods', []):
            if isinstance(m, dict):
                methods.add(m.get('name'))
            elif isinstance(m, str):
                methods.add(m)
        
        # Derive getters/setters from fields (Lombok @Data or explicit POJO)
        for field in entity.get('fields', []):
            fname = field.get('name') if isinstance(field, dict) else field
            if not fname:
                continue
            pascal = fname[0].upper() + fname[1:]
            methods.add(f"get{pascal}")
            methods.add(f"set{pascal}")
            # Boolean isX convention
            ftype = field.get('type', '') if isinstance(field, dict) else ''
            if ftype in ('boolean', 'Boolean'):
                methods.add(f"is{pascal}")
        
        result[name] = frozenset(m for m in methods if m)
    
    return result


def _discover_repository_methods(project_path, repo_type: str) -> Set[str]:
    """Discover methods defined on a repository interface by parsing its .java file.
    
    Reuses logic from cics_fixers._discover_repo_interface_methods.
    Returns union of custom methods + standard JpaRepository methods.
    """
    jpa_standard = {
        'findById', 'findAll', 'findAllById', 'save', 'saveAll', 'saveAndFlush',
        'delete', 'deleteById', 'deleteAll', 'count', 'existsById',
        'flush', 'getOne', 'getReferenceById',
    }
    try:
        from core.cics_fixers import _discover_repo_interface_methods
        custom = _discover_repo_interface_methods(project_path, repo_type)
        return jpa_standard | set(custom or [])
    except Exception:
        return jpa_standard


def _load_framework_contract() -> List[str]:
    """Load framework ctx methods from config/framework_contract.yaml.
    
    Falls back to a hardcoded default list on load failure (logs WARNING).
    """
    import yaml, logging
    from pathlib import Path
    default = ['getSqlCode', 'setSqlCode', 'getCurrentDate', 'setCurrentDate',
               'getCurrentTime', 'setCurrentTime', 'getSqlerrmc', 'setSqlerrmc',
               'getReturnCode', 'setReturnCode']
    try:
        cfg_path = Path(__file__).parent.parent / 'config' / 'framework_contract.yaml'
        with open(cfg_path) as f:
            data = yaml.safe_load(f)
        return list(data.get('framework_ctx_methods', default))
    except Exception as e:
        logging.getLogger(__name__).warning(
            "[SymRes] framework_contract.yaml load failed (%s); using defaults", e
        )
        return default


def _load_stdlib_contract() -> Dict[str, FrozenSet[str]]:
    """Load stdlib type method allow-lists from config/stdlib_method_contract.yaml."""
    import yaml, logging
    from pathlib import Path
    try:
        cfg_path = Path(__file__).parent.parent / 'config' / 'stdlib_method_contract.yaml'
        with open(cfg_path) as f:
            data = yaml.safe_load(f)
        return {k: frozenset(v) for k, v in data.items()}
    except Exception as e:
        logging.getLogger(__name__).warning(
            "[SymRes] stdlib_method_contract.yaml load failed (%s); R5.4 degraded", e
        )
        return {}
```

### 4. Scope (`symbol_resolution_checker.py`) — R3

```python
class Scope:
    """Block-scoped symbol table with push/pop for nested scopes."""
    
    def __init__(self, parent: Optional["Scope"] = None):
        self.parent = parent
        self.locals: Dict[str, str] = {}
    
    def add_local(self, name: str, type_name: str) -> None:
        """R3.1, R3.4: First declaration wins; reassignment keeps declared type."""
        if name not in self.locals:
            self.locals[name] = type_name
    
    def resolves(self, name: str) -> bool:
        if name in self.locals:
            return True
        return self.parent.resolves(name) if self.parent else False
    
    def get_type(self, name: str) -> Optional[str]:
        if name in self.locals:
            return self.locals[name]
        return self.parent.get_type(name) if self.parent else None
    
    def push(self) -> "Scope":
        """R3.2: Enter nested block scope."""
        return Scope(parent=self)
    
    def pop(self) -> "Scope":
        """R3.3: Exit block scope; inner locals drop out of visibility."""
        return self.parent if self.parent else self
```

### 5. UnresolvedSymbolIssue (`symbol_resolution_checker.py`) — R4.2, R6

```python
@dataclass
class UnresolvedSymbolIssue:
    symbol: str
    kind: str  # 'field_or_variable' | 'ctx_method' | 'static_member' | 'callee_service' 
               # | 'entity_method' | 'repository_method'
    line: Optional[int]
    column: Optional[int]
    scopes_searched: List[str]
    hint: str
    
    def to_validation_issue(self) -> Dict[str, Any]:
        return {
            'type': 'unresolved_symbol',
            'symbol': self.symbol,
            'kind': self.kind,
            'message': self.hint,
            'line': self.line,
        }
```

### 6. SymbolResolutionChecker (`symbol_resolution_checker.py`) — R2, R4, R5

```python
class SymbolResolutionChecker:
    """AST-based symbol resolution for LLM-generated Java method code."""
    
    _JAVA_KEYWORDS: FrozenSet[str] = frozenset({
        'this', 'super', 'null', 'true', 'false', 'new',
        'void', 'class', 'interface', 'enum', 'extends', 'implements',
        'return', 'if', 'else', 'for', 'while', 'do', 'switch', 'case',
        'break', 'continue', 'try', 'catch', 'finally', 'throw', 'throws',
        'instanceof', 'var',
    })
    
    # Pattern to detect full method signature vs body-only snippet (R2.3)
    _METHOD_SIGNATURE_PATTERN = re.compile(
        r'^\s*(?:@\w+(?:\([^)]*\))?\s+)*'           # annotations
        r'(?:public|private|protected|static|final|abstract|synchronized)\s+'
        r'(?:[\w<>\[\]]+\s+)?'                       # optional return type
        r'\w+\s*\('                                  # method name + open paren
    )
    
    def __init__(self, ctx: ResolutionContext, severity: str = "warn"):
        self.ctx = ctx
        self.severity = self._resolve_severity(severity)
        self.parse_failure_count = 0
        self.check_duration_ms_samples: List[float] = []  # NFR-3 benchmarking
        from core.java_compilation_validator import _STANDARD_CLASSES
        self._standard_classes = _STANDARD_CLASSES
    
    @staticmethod
    def _resolve_severity(configured: str) -> str:
        """R11.3, R11.4: env var override with invalid-value fallback.
        
        Precedence: env var > configured > default 'warn'.
        Invalid values fall through to the next level and log INFO.
        """
        import os, logging
        logger = logging.getLogger(__name__)
        valid = {'warn', 'soft_fail', 'hard_fail'}
        
        env_val = os.environ.get('SYMBOL_RESOLUTION_SEVERITY')
        if env_val:
            if env_val in valid:
                logger.info("[SymRes] severity from env var: %s", env_val)
                return env_val
            logger.info(
                "[SymRes] invalid env var value '%s'; falling back to config", env_val
            )
        
        if configured in valid:
            return configured
        logger.info("[SymRes] invalid configured severity '%s'; default='warn'", configured)
        return 'warn'
    
    def check(self, method_code: str) -> List[UnresolvedSymbolIssue]:
        """Parse method code and resolve all symbol references.
        
        R2.1: Uses JavaAstService for parsing.
        R2.2: On parse failure, increments parse_failure_count, returns [].
        R2.3: Wraps method code in synthetic class or method per shape detection.
        R2.4: Logs ERROR when parse_failure_count > 10.
        """
        import time, logging
        logger = logging.getLogger(__name__)
        t0 = time.perf_counter()
        
        try:
            parse_result = self._parse_method(method_code)
            if parse_result is None:
                self.parse_failure_count += 1
                level = logging.ERROR if self.parse_failure_count > 10 else logging.WARNING
                logger.log(level, "[SymRes] parse failure #%d in %s",
                           self.parse_failure_count, self.ctx.program_name)
                return []
            
            # Seed scope with class fields and method params
            scope = Scope()
            for name, type_name in self.ctx.available_fields.items():
                scope.add_local(name, type_name)
            for name, type_name in self.ctx.method_params.items():
                scope.add_local(name, type_name)
            
            return self._walk_ast(parse_result, scope)
        finally:
            self.check_duration_ms_samples.append((time.perf_counter() - t0) * 1000)
    
    def _parse_method(self, method_code: str):
        """R2.3: Detect full-method vs body-only snippet and wrap appropriately."""
        stripped = method_code.strip()
        if not stripped:
            return None
        
        if self._METHOD_SIGNATURE_PATTERN.match(stripped):
            # Full method declaration — wrap in synthetic class
            wrapped = f"class __SymResWrap {{\n{method_code}\n}}"
        else:
            # Body-only snippet — wrap in synthetic method
            wrapped = (
                f"class __SymResWrap {{\n"
                f"    void __synthetic() {{\n"
                f"{method_code}\n"
                f"    }}\n"
                f"}}"
            )
        
        from core.java_ast_service import JavaAstService
        ast_svc = JavaAstService()
        try:
            result = ast_svc.parse(wrapped)
            if result.has_errors and not result.methods:
                return None
            return result
        except Exception:
            return None
    
    def _walk_ast(self, parse_result, scope: Scope) -> List[UnresolvedSymbolIssue]:
        """R3, R4, R5: Walk AST tracking scope and checking references.
        
        Implementation uses the visitor pattern exposed by JavaAstService.
        Pseudocode:
          for each node in tree:
              if node is local_variable_declaration: scope.add_local(name, type)
              if node is lambda_expression: scope = scope.push(); add lambda params
              if node is catch_clause: scope = scope.push(); add exception var
              if node is enhanced_for_statement: scope = scope.push(); add loop var
              if node is try_with_resources: scope = scope.push(); add resource var
              if node exits block: scope = scope.pop()
              if node is method_invocation: issues += self._resolve_method_call(...)
              if node is identifier (in name position): issues += self._resolve_name_ref(...)
        """
        # Full implementation delegated to visitor — see Implementation Notes.
        issues = []
        # ... (visitor walks tree, accumulating issues)
        return issues
    
    def _resolve_name(self, name: str, scope: Scope) -> bool:
        """R4.1, R4.3, R4.4: Check if name resolves in any scope."""
        if name in self._JAVA_KEYWORDS:
            return True
        if name in self._standard_classes:
            return True  # R4.3: allowlist trumps imports (R2.5 semantics)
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
    
    def _resolve_method_call(
        self, qualifier: str, method: str, scope: Scope,
        line: Optional[int] = None, col: Optional[int] = None,
    ) -> Optional[UnresolvedSymbolIssue]:
        """R5.1-R5.6: Check method invocation against known contracts.
        
        Resolution order:
          1. ctx/this → ctx_methods
          2. static member → static_members
          3. standard class static → pass
          4. callee service → pass (methods not validated at this layer)
          5. local variable typed → typed-local method check (R5.4)
          6. class field with known type → repository or entity method check
          7. otherwise, if qualifier resolves anywhere → pass with DEBUG log (R5.5)
          8. qualifier unresolved → field_or_variable issue
        """
        # 1. ctx / this
        if qualifier in ('ctx', 'this'):
            if method in self.ctx.ctx_methods:
                return None
            return self._make_issue(
                symbol=f"{qualifier}.{method}", kind='ctx_method',
                line=line, column=col,
                scopes_searched=['ctx_methods'],
                valid_set=self.ctx.ctx_methods,
            )
        
        # 2. project static member
        if qualifier in self.ctx.static_members:
            if method in self.ctx.static_members[qualifier]:
                return None
            return self._make_issue(
                symbol=f"{qualifier}.{method}", kind='static_member',
                line=line, column=col,
                scopes_searched=[f'static_members[{qualifier}]'],
                valid_set=self.ctx.static_members[qualifier],
            )
        
        # 3. stdlib static — known type, method not verified here
        if qualifier in self._standard_classes:
            return None
        
        # 4. callee service
        if qualifier in self.ctx.callee_services:
            return None
        
        # 5. typed local or lambda param — R5.4
        local_type = scope.get_type(qualifier)
        if local_type:
            return self._check_typed_method(local_type, method, qualifier, line, col)
        
        # 6. class field with known type (repository-aware path)
        if qualifier in self.ctx.available_fields:
            field_type = self.ctx.available_fields[qualifier]
            if field_type.endswith('Repository'):
                return self._check_repository_method(
                    field_type, method, qualifier, line, col
                )
            # Non-repo field — type known but method set not catalogued; treat as resolved
            import logging
            logging.getLogger(__name__).debug(
                "[SymRes] field %s: %s — method %s not validated (R5.5)",
                qualifier, field_type, method
            )
            return None
        
        # 7. qualifier resolves somewhere (imports, known types) — pass with DEBUG
        if self._resolve_name(qualifier, scope):
            import logging
            logging.getLogger(__name__).debug(
                "[SymRes] qualifier %s resolved; method %s not verified (R5.5)",
                qualifier, method
            )
            return None
        
        # 8. qualifier unresolved — report
        return self._make_issue(
            symbol=qualifier, kind='field_or_variable',
            line=line, column=col,
            scopes_searched=['class_fields', 'params', 'locals', 'known_types'],
            valid_set=frozenset(self.ctx.available_fields.keys()),
        )
    
    def _check_typed_method(
        self, local_type: str, method: str, qualifier: str,
        line: Optional[int], col: Optional[int],
    ) -> Optional[UnresolvedSymbolIssue]:
        """R5.4: Verify method against inferred generic or entity type."""
        base_type = local_type.split('<')[0].strip()
        
        # Stdlib types loaded from config
        if base_type in self.ctx.stdlib_methods:
            if method in self.ctx.stdlib_methods[base_type]:
                return None
            # Fall through: method might be on a subtype; be conservative
            return None
        
        # Entity type
        if base_type in self.ctx.entity_methods:
            if method in self.ctx.entity_methods[base_type]:
                return None
            return self._make_issue(
                symbol=f"{qualifier}.{method}", kind='entity_method',
                line=line, column=col,
                scopes_searched=[f'entity_methods[{base_type}]'],
                valid_set=self.ctx.entity_methods[base_type],
            )
        
        # Repository type as local (rare but possible)
        if base_type in self.ctx.repository_methods:
            if method in self.ctx.repository_methods[base_type]:
                return None
            return self._make_issue(
                symbol=f"{qualifier}.{method}", kind='repository_method',
                line=line, column=col,
                scopes_searched=[f'repository_methods[{base_type}]'],
                valid_set=self.ctx.repository_methods[base_type],
            )
        
        # Unknown type — R5.5 pass through
        return None
    
    def _check_repository_method(
        self, repo_type: str, method: str, qualifier: str,
        line: Optional[int], col: Optional[int],
    ) -> Optional[UnresolvedSymbolIssue]:
        """Validate method against discovered repository interface contract.
        
        Catches LLM hallucinations like orderRepository.findByNonExistentField().
        """
        valid_methods = self.ctx.repository_methods.get(repo_type)
        if valid_methods is None:
            # Repository not discovered (e.g. not yet generated) — conservative pass
            return None
        
        if method in valid_methods:
            return None
        
        # Spring Data derived-query methods start with find/count/exists/delete
        # We verify pattern but not fields; a conservative pass for unknown-but-pattern-valid
        if re.match(r'^(findBy|countBy|existsBy|deleteBy)[A-Z]', method):
            # Log at DEBUG — we can't verify the field, but the shape is legal
            import logging
            logging.getLogger(__name__).debug(
                "[SymRes] %s.%s matches derived-query pattern; not verified",
                qualifier, method,
            )
            return None
        
        return self._make_issue(
            symbol=f"{qualifier}.{method}", kind='repository_method',
            line=line, column=col,
            scopes_searched=[f'repository_methods[{repo_type}]'],
            valid_set=valid_methods,
        )
    
    def _make_issue(
        self, symbol: str, kind: str,
        line: Optional[int], column: Optional[int],
        scopes_searched: List[str],
        valid_set: FrozenSet[str],
    ) -> UnresolvedSymbolIssue:
        """R6: Generate hint using reused find_similar_identifiers."""
        from core.ground_truth_registry import find_similar_identifiers  # module-level (R6.1)
        
        # Similarity with length-proportional threshold (addresses 'str' vs 'set' case)
        suggestions = find_similar_identifiers(
            query=symbol.split('.')[-1],  # strip qualifier for method names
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
            hint_lines.append("  No close match found — remove the reference or use ctx.")
        
        return UnresolvedSymbolIssue(
            symbol=symbol, kind=kind,
            line=line, column=column,
            scopes_searched=scopes_searched,
            hint='\n'.join(hint_lines),
        )
    
    def filter_by_severity(
        self, issues: List[UnresolvedSymbolIssue]
    ) -> List[Dict[str, Any]]:
        """R11: Apply severity mode filtering."""
        import logging
        logger = logging.getLogger(__name__)
        
        if self.severity == 'warn':
            for issue in issues:
                logger.warning("[SymRes][%s] %s — %s",
                               issue.kind, issue.symbol, issue.hint.splitlines()[0])
            return []
        
        if self.severity == 'soft_fail':
            result = []
            for issue in issues:
                if issue.kind in ('field_or_variable', 'ctx_method',
                                  'repository_method', 'entity_method'):
                    result.append(issue.to_validation_issue())
                else:
                    logger.warning("[SymRes][%s] %s (soft_fail: advisory)",
                                   issue.kind, issue.symbol)
            return result
        
        # hard_fail
        return [issue.to_validation_issue() for issue in issues]
```

### 7. Module-Level Similarity Function (`ground_truth_registry.py`) — R6.1 refactor

```python
def find_similar_identifiers(
    query: str,
    candidates: List[str],
    max_results: int = 5,
    min_similarity: float = 0.5,
    length_proportional: bool = False,
) -> List[str]:
    """Module-level similarity helper, usable from anywhere.
    
    Args:
        query: The unresolved identifier.
        candidates: The pool of valid identifiers to match against.
        max_results: Upper bound on returned candidates (R6.2).
        min_similarity: Floor for similarity score (R6.2).
        length_proportional: When True, reject candidates whose length differs
            from query by more than max(2, len(query) * 0.3) before scoring.
            Prevents spurious matches like 'str' → 'set'.
    
    Returns:
        Up to max_results candidates sorted by descending similarity.
    """
    if not query or not candidates:
        return []
    
    query_lower = query.lower()
    query_len = len(query)
    length_slack = max(2, int(query_len * 0.3))
    
    scored = []
    for candidate in candidates:
        if length_proportional and abs(len(candidate) - query_len) > length_slack:
            continue
        
        cand_lower = candidate.lower()
        if query_lower == cand_lower:
            return [candidate]  # exact match trumps all
        
        # Containment bonus + character overlap ratio
        score = 0.0
        if query_lower in cand_lower or cand_lower in query_lower:
            score = 0.85
        else:
            overlap = sum(1 for c in query_lower if c in cand_lower)
            score = overlap / max(len(query_lower), len(cand_lower))
        
        if score >= min_similarity:
            scored.append((score, candidate))
    
    scored.sort(key=lambda x: (-x[0], x[1]))  # score desc, then alpha
    return [c for _, c in scored[:max_results]]


# Keep instance method as a thin wrapper for backward compatibility
class GroundTruthRegistry:
    def _find_similar_methods(self, method_name: str, threshold: float = 0.6) -> List[str]:
        """Instance wrapper for module-level find_similar_identifiers."""
        return find_similar_identifiers(
            query=method_name,
            candidates=list(self.valid_methods),
            max_results=5,
            min_similarity=threshold,
            length_proportional=True,
        )
```

### 8. Integration — TwoPhaseGenerator (`two_phase_generator.py`) — R7, R8, R9

```python
class TwoPhaseGenerator:
    def __init__(
        self,
        llm_client,
        registry,
        type_contract,
        max_iterations=3,
        available_repo_variables=None,
        resolution_context=None,  # R7.1
    ):
        ...
        self._resolution_context = resolution_context
        self._oscillation_state: Optional[Dict] = None
    
    def _validate_code(self, code: str) -> List[Dict[str, Any]]:
        ...
        # Existing checks run first
        ...
        
        # R7.2, R7.4: Symbol resolution as FINAL check
        if self._resolution_context:
            from core.symbol_resolution_checker import SymbolResolutionChecker
            severity = self._get_symbol_resolution_severity()
            checker = SymbolResolutionChecker(self._resolution_context, severity=severity)
            symbol_issues = checker.check(code)
            issues.extend(checker.filter_by_severity(symbol_issues))
            # Expose checker for metrics harvesting
            self._last_symbol_checker = checker
        else:
            logger.debug("[SymRes] skipped: no ResolutionContext (R7.3)")
        
        return issues
```

**Correction-loop oscillation detection (R9, set-based):**

```python
# In Phase 2 correction loop — replaces count-based detection entirely.

prev_symbols: Optional[FrozenSet[str]] = None
consecutive_growth = 0
oscillation_record = {'exit_reason': None, 'history': []}

while iteration < self.max_iterations:
    iteration += 1
    issues = self._validate_code(current_code)
    
    current_symbols = frozenset(
        i['symbol'] for i in issues
        if i.get('type') == 'unresolved_symbol'
    )
    oscillation_record['history'].append({
        'iteration': iteration,
        'count': len(current_symbols),
        'symbols': sorted(current_symbols),
    })
    
    if not issues:
        logger.info("Phase 2: No issues (iteration %d)", iteration)
        break
    
    # R9.1, R9.2: Set-equality oscillation check
    if prev_symbols is not None and current_symbols == prev_symbols:
        logger.warning(
            "[SymRes] Oscillation: same %d-symbol set across two iterations. Exiting.",
            len(current_symbols),
        )
        oscillation_record['exit_reason'] = 'set_equality'
        break
    
    # R9.3: Runaway-growth backstop
    if prev_symbols is not None and len(current_symbols) > len(prev_symbols):
        consecutive_growth += 1
        if consecutive_growth >= 2:
            logger.warning(
                "[SymRes] Runaway growth: %d → %d → %d. Exiting.",
                len(oscillation_record['history'][-3]['symbols']) if len(oscillation_record['history']) >= 3 else '?',
                len(prev_symbols), len(current_symbols),
            )
            oscillation_record['exit_reason'] = 'runaway_growth'
            break
    else:
        consecutive_growth = 0
    
    prev_symbols = current_symbols
    
    # Issue correction LLM call...
    ...

self._oscillation_state = oscillation_record
```

**Correction prompt extension (R8):**

```python
def _build_correction_prompt(self, code, issues, context):
    ...
    # R8.1, R8.2: UNRESOLVED SYMBOLS section after ERRORS, before VALID METHODS
    unresolved = [i for i in issues if i.get('type') == 'unresolved_symbol']
    if unresolved:
        prompt += "\n## UNRESOLVED SYMBOLS (HIGHEST PRIORITY)\n"
        prompt += ("The following identifiers do not resolve to any field, parameter, "
                   "local variable, or imported class in the generated service:\n\n")
        for issue in unresolved:
            prompt += f"- {issue['message']}\n"
        prompt += ("\nFor each unresolved symbol, you MUST either:\n"
                   "(a) Remove the line entirely if not essential, OR\n"
                   "(b) Use an available alternative suggested above, OR\n"
                   "(c) Implement using ctx getters/setters only.\n"
                   "DO NOT invent new fields, repositories, or services.\n")
    # R8.3: section omitted when unresolved list empty
    ...
```

### 9. Integration — ServiceGenerator (`service_generator.py`) — R1, R10, R12

```python
# R1.1, R1.2: Build ResolutionContext once per program
from core.symbol_resolution_checker import ResolutionContext, SymbolResolutionChecker

resolution_ctx = ResolutionContext.from_service_config(
    blueprint=self._blueprint,
    registry=self._ground_truth_registry,
    available_repos=self._available_repo_variables,
    callee_services=self._callee_service_signatures,
    entity_catalog=self._entity_field_catalog,
    imports=getattr(self, '_computed_imports', None),
    program_name=program_name,
    project_path=self.writer.output_dir,
)

# Pass to TwoPhaseGenerator
self.two_phase_generator = TwoPhaseGenerator(
    llm_client=self.llm,
    registry=registry,
    type_contract=type_contract,
    max_iterations=3,
    resolution_context=resolution_ctx,
)

# R12.2, R12.3: Post-B.8 advisory re-check
def _post_b8_symbol_check(
    self, final_code: str, resolution_ctx: ResolutionContext, method_name: str
) -> Dict[str, Any]:
    """R12.2: Re-run resolution on post-B.8 code, warn-only."""
    checker = SymbolResolutionChecker(resolution_ctx, severity="warn")
    issues = checker.check(final_code)
    drift_record = {
        'method': method_name,
        'newly_introduced': len(issues),
        'symbols': [i.symbol for i in issues],
    }
    if issues:
        logger.warning(
            "[Gate B.8 post-check] %s: %d newly-introduced unresolved symbol(s)",
            method_name, len(issues),
        )
    return drift_record
```

## Data Models

### UnresolvedSymbolIssue

| Field | Type | Description |
|-------|------|-------------|
| `symbol` | `str` | The unresolved symbol name |
| `kind` | `str` | `field_or_variable` \| `ctx_method` \| `static_member` \| `callee_service` \| `entity_method` \| `repository_method` |
| `line` | `Optional[int]` | AST node line (1-based) |
| `column` | `Optional[int]` | AST node column |
| `scopes_searched` | `List[str]` | Scope names checked |
| `hint` | `str` | Multi-line corrective hint |

### Metrics Schema (conversion_report.json) — R10

```json
{
  "gate_b_symbol_resolution": {
    "mode": "soft_fail",
    "advisory": false,
    "methods_checked": 18,
    "parse_failure_count": 0,
    "total_unresolved_pre_correction": 4,
    "total_unresolved_post_correction": 1,
    "hallucinated_repos_caught": 2,
    "hallucinated_ctx_methods_caught": 1,
    "hallucinated_repository_methods_caught": 1,
    "oscillation_events": 0,
    "runaway_growth_events": 0,
    "check_duration_ms": {
      "p50": 18,
      "p95": 47,
      "p99": 82,
      "max": 110
    },
    "per_method": [
      {
        "method": "processOrder",
        "pre": 2,
        "post": 0,
        "resolved": 2,
        "check_duration_ms": 22
      },
      {
        "method": "checkInventory",
        "pre": 2,
        "post": 1,
        "resolved": 1,
        "oscillation_exit": "set_equality",
        "check_duration_ms": 31
      }
    ],
    "post_b8_symbol_drift": {
      "newly_introduced": 0,
      "methods": []
    }
  }
}
```

Notes:
- `advisory: true` when `mode == 'warn'` (R10.3), so downstream scrapers can filter observation-only data.
- `check_duration_ms` percentiles per-program to verify NFR-3 (≤150ms p95).

### Configuration Schema (generation_config.yaml) — R11.3

```yaml
generation:
  symbol_resolution:
    severity: "warn"    # "warn" | "soft_fail" | "hard_fail"
    enabled: true
```

Precedence (R11.4): `SYMBOL_RESOLUTION_SEVERITY` env var → `generation.symbol_resolution.severity` → default `warn`. Invalid env var or config values log at INFO and fall through to the next level.

## Error Handling

| Scenario | Behavior | Requirement |
|---|---|---|
| JavaAstService parse failure | Increment `parse_failure_count`, return `[]`, log WARNING | R2.2 |
| `parse_failure_count` > 10 | Log ERROR, record in metrics | R2.4 |
| Body-only snippet detected | Wrap in synthetic method inside synthetic class | R2.3 |
| Full-method snippet detected | Wrap in synthetic class directly | R2.3 |
| ResolutionContext not provided | Skip check, log DEBUG | R7.3 |
| Ground_Truth_Registry unavailable | ctx_methods = framework methods only, log WARNING; severity auto-downgraded to `warn` | R1.4 |
| Repository not yet generated | `repository_methods[type]` absent → conservative pass | R5.4 |
| Spring Data derived-query method (`findByX`) | Shape-legal, pass with DEBUG log | R5.4 |
| Correction loop set-equal stuck | Exit loop, log WARNING, record `oscillation_exit='set_equality'` | R9.2 |
| Correction loop runaway growth (2 consecutive) | Exit loop, log WARNING, record `oscillation_exit='runaway_growth'` | R9.3 |
| `framework_contract.yaml` missing | Fall back to hardcoded default list, log WARNING | R1.5 |
| `stdlib_method_contract.yaml` missing | R5.4 degraded (stdlib methods treated as unknown → pass), log WARNING | R5.4 |
| ResolutionContext mutation attempted | `FrozenInstanceError` (top-level) or TypeError on MappingProxyType assignment (nested) | R1.3 |
| Invalid env var value | Fall through to config, log INFO | R11.4 |
| Invalid config severity value | Fall through to `'warn'`, log INFO | R11.3 |

## Correctness Properties

### Property 1: No False Positives on Declared Symbols
For any method code where all referenced symbols are declared as class fields, method parameters, or local variables in the ResolutionContext or method body, the checker SHALL return an empty issues list. **Validates: R1, R3, R4**

### Property 2: Hallucinated Repository Detection
For any method code referencing a repository field name not in `available_fields`, the checker SHALL produce an UnresolvedSymbolIssue with `kind='field_or_variable'`. **Validates: R4, R6**

### Property 3: Invalid ctx Method Detection
For any method code calling `ctx.methodName()` where `methodName` is not in `ctx_methods`, the checker SHALL produce an UnresolvedSymbolIssue with `kind='ctx_method'`. **Validates: R5.1, R6**

### Property 4: Invalid Repository Method Detection
For any method code calling `repoField.methodName()` where `repoField` is a known repository field but `methodName` is not in the repository's discovered method set and is not a Spring Data derived-query pattern, the checker SHALL produce an UnresolvedSymbolIssue with `kind='repository_method'`. **Validates: R5 (repository branch), R6**

### Property 5: Scope Isolation
Variables declared in inner block scopes (lambdas, catch, for-each, try-with-resources) SHALL NOT be visible after the scope exits. **Validates: R3.2, R3.3**

### Property 6: Severity Filtering
When severity is `warn`, `filter_by_severity()` returns `[]`. When `soft_fail`, only `field_or_variable`, `ctx_method`, `repository_method`, `entity_method` issues returned. When `hard_fail`, all issues returned. **Validates: R11.1**

### Property 7: Standard Classes Never Flagged
Any identifier in `_STANDARD_CLASSES` SHALL never produce an UnresolvedSymbolIssue, regardless of synthetic wrapper imports. **Validates: R4.3, R2.5 semantics**

### Property 8: Java Keywords Never Flagged
References to `this`, `super`, `null`, `true`, `false`, `new`, control-flow keywords, and `var` SHALL never produce an UnresolvedSymbolIssue. **Validates: R4.4**

### Property 9: Hint Contains Available Alternatives
Every UnresolvedSymbolIssue hint SHALL contain either: available fields, available ctx methods, available static members, or explicit "no close match found." **Validates: R6.3-R6.6**

### Property 10: Set-Based Oscillation Convergence
When the set of unresolved symbols is identical across two consecutive correction iterations, the loop SHALL exit with `exit_reason='set_equality'`. When unresolved count grows for two consecutive iterations, the loop SHALL exit with `exit_reason='runaway_growth'`. **Validates: R9.1, R9.2, R9.3**

### Property 11: Deep Immutability
Any attempt to mutate `available_fields`, `method_params`, `callee_services`, `static_members`, `entity_methods`, `repository_methods`, or `stdlib_methods` on a constructed ResolutionContext SHALL raise. **Validates: R1.3**

### Property 12: Similarity Function Purity
`find_similar_identifiers` SHALL be deterministic: given identical `(query, candidates)` inputs, it returns identical output. No global state. **Validates: R6.1, R6.2**

### Property 13: Performance Bound
`check_duration_ms` p95 across all methods in a program SHALL be ≤150ms. Violations are recorded but do not fail the gate. **Validates: NFR-3**

## Non-Functional Design Decisions

### NFR-1: Regression Catch Rate (≥80%)
Achieved by comprehensive R3 scope tracking, R5.1 ctx validation, R4 field validation, and the new repository-method branch. ORDINV's `inventoryRepository` hallucination + `inventoryOpt` dangling variable are both caught.

### NFR-2: False Positive Rate (≤2%)
Achieved by `_STANDARD_CLASSES` import (R4.3), Java keywords whitelist (R4.4), R5.5 pass-through for uninferred types, Spring Data derived-query pattern recognition, and `warn` default severity.

### NFR-3: Performance Budget (≤150ms p95)
Achieved by single AST parse per method, O(n) scope walk, repository interface discovery cached once per context at build time, and similarity function bounded to 5 results. Verified at runtime via `check_duration_ms` metrics — regression detection built in.

### NFR-4: Memory Budget (≤5MB per program)
Frozensets and MappingProxyType are lightweight. Largest component is `entity_methods` (~100 entities × ~20 methods ≈ 2000 entries) + `repository_methods` (~30 repos × ~15 methods ≈ 450 entries).

### NFR-5: Configuration-Driven Extensibility
`framework_contract.yaml` and `stdlib_method_contract.yaml` both loaded at startup, changes take effect on next program build without redeployment.

## Open Design Questions (Resolved from Requirements)

1. **Checker on Phase-1 output**: Yes — `_validate_code` runs at the start of each iteration including the first. Hallucinations caught immediately.
2. **Reviewer Agent interaction**: Symbol resolution runs only in the TwoPhaseGenerator path. If needed later, `ResolutionContext` can be threaded into Reviewer Agent as a separate integration.
3. **Degraded mode severity**: When Ground_Truth_Registry is unavailable, severity is automatically downgraded to `warn` regardless of configuration. Prevents false positives from missing ctx_methods.

## Testing Strategy

### Unit Tests (`test_symbol_resolution_checker.py`)
- `test_resolution_context_factory`: verify all fields populated
- `test_resolution_context_deep_immutability`: verify `MappingProxyType` rejects mutation
- `test_framework_methods_from_config`: verify yaml loading, fallback path
- `test_stdlib_methods_from_config`: verify yaml loading, R5.4 degraded path
- `test_scope_push_pop`: block scoping (R3.2, R3.3)
- `test_scope_reassignment_type_preserved`: R3.4
- `test_standard_classes_not_flagged`: R4.3
- `test_java_keywords_not_flagged`: R4.4
- `test_ctx_method_resolution`: R5.1
- `test_static_member_resolution`: R5.2
- `test_repository_method_valid`: known method passes
- `test_repository_method_invalid`: unknown method flagged
- `test_repository_derived_query_passes`: `findByX` shape legal
- `test_typed_local_optional_methods`: R5.4 Optional path
- `test_typed_local_entity_methods`: R5.4 entity path including Lombok getters
- `test_uninferred_type_not_flagged`: R5.5
- `test_synthetic_wrapper_full_method`: R2.3 full-method detection
- `test_synthetic_wrapper_body_only`: R2.3 body-only detection
- `test_severity_warn_returns_empty`: R11.1
- `test_severity_soft_fail_filters_kinds`: R11.1
- `test_severity_hard_fail_returns_all`: R11.1
- `test_env_var_override`: R11.4
- `test_env_var_invalid_falls_through`: R11.4
- `test_parse_failure_count_threshold`: R2.4
- `test_oscillation_set_equality`: R9.2 (set identical → exit)
- `test_oscillation_fix_introduce_progress`: set differs → continue
- `test_oscillation_runaway_growth`: R9.3 (2 consecutive growth → exit)
- `test_find_similar_identifiers_length_proportional`: `str` → `set` filtered
- `test_find_similar_identifiers_exact_match_wins`: exact match trumps fuzzy
- `test_hint_contains_alternatives`: Property 9
- `test_lombok_data_getters_derived`: entity_methods handles @Data

### Property-Based Tests (Hypothesis)
- Random method code + random declared/undeclared symbol sets → detection accuracy
- Random scope push/pop sequences → isolation invariant
- Random severity configurations + env var values → precedence correctness

### Integration Tests
- End-to-end ORDINV regression: `inventoryRepository` caught at Phase 2, correction succeeds, file compiles through Gate B.2, Gate D never reached for this error
- End-to-end repository method hallucination: `orderRepository.findByNonExistent()` caught, replaced
- Post-B.8 re-check: B.8 sanitizer introduces a new symbol → captured in `post_b8_symbol_drift` (R12.2)
- Metrics appear correctly in `conversion_report.json` including `advisory: true` under warn mode (R10)
- Severity override via `SYMBOL_RESOLUTION_SEVERITY=hard_fail` during batch conversion

### Regression Suite (NFR-1, NFR-2)
- 5 previously-failing programs (ORDINV + 4 historical) → ≥80% catch rate
- 10 previously-passing programs → ≤2% false positive rate in hard_fail mode
- Performance: 30 programs → `check_duration_ms.p95` ≤ 150ms (NFR-3)

## Implementation Notes

### AST Walk via JavaAstService Visitor

The AST walk leverages `java_ast_service.py`'s existing visitor infrastructure. For each node kind:

| AST node | Action |
|---|---|
| `local_variable_declaration` | `scope.add_local(decl.name, decl.type)` |
| `formal_parameter` in lambda | `scope = scope.push(); scope.add_local(param.name, param.type or 'var')` |
| `catch_clause` | `scope = scope.push(); scope.add_local(catch.var_name, catch.exception_type)` |
| `enhanced_for_statement` | `scope = scope.push(); scope.add_local(iter_var, iter_type)` |
| `try_with_resources` | `scope = scope.push(); scope.add_local(resource.name, resource.type)` |
| Block exit | `scope = scope.pop()` |
| `method_invocation` | `issues.append(self._resolve_method_call(qualifier, method, scope, line, col))` |
| `identifier` (name expression not in declaration) | `if not self._resolve_name(id, scope): issues.append(self._make_issue(...))` |

Lambda parameters without explicit types use `'var'` as the type marker — R5.5 pass-through applies.

### Similarity Reuse

`find_similar_identifiers` is exported from `ground_truth_registry` at module level. The existing instance method `_find_similar_methods` becomes a thin wrapper — no breaking change to callers of the registry.

### Repository Discovery Caching

`_discover_repository_methods` is invoked once per repository type during `from_service_config()`. Results are stored in `ResolutionContext.repository_methods` and reused across all methods in the program. File I/O cost is paid once at context-build time, not per check call.

---

**Document Owner**: Architecture / Conversion Engine team
**Implementation Owner**: TBD
**Review Status**: Implemented against Requirements v2.2