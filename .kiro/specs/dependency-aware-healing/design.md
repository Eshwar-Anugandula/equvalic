# Design Document: Dependency-Aware Healing

## Overview

This feature introduces a `DependencyResolver` class that wraps the existing Maven validator functions (`_build_package_to_module_map`, `_parse_pom_dependencies`, `_add_dependency_to_pom`) and integrates them into the `PostCompilationHealingModule`. The resolver sits between the `ErrorCollapser` (which identifies root causes) and the healing module (which applies fixes), providing three capabilities:

1. **POM-dependency-aware import injection** — verifies/adds POM `<dependency>` entries before injecting imports
2. **Package→module map resolution** — replaces the brute-force `rglob` scan with the Maven validator's package→module map for class resolution
3. **Dependency-aware type inference** — scans dependent module source files for real type signatures instead of relying solely on `enhanced_registry`

The design is fully backward-compatible: when `project_root` is not provided or no parent `pom.xml` exists, the healing module operates exactly as before.

## Architecture

```mermaid
graph TD
    subgraph "Gate D Pipeline"
        EC[ErrorCollapser] --> |grouped errors| HM[PostCompilationHealingModule]
        HM --> |"_heal_missing_import<br/>_heal_missing_package<br/>_heal_type_mismatch"| DR[DependencyResolver]
        DR --> |"POM check / map lookup / type scan"| MV["Maven Validator Functions<br/>(_parse_pom_dependencies,<br/>_build_package_to_module_map,<br/>_add_dependency_to_pom)"]
        DR --> |"fallback when resolver unavailable"| FS["Existing File-System Scan<br/>(_discover_import_in_project)"]
    end

    subgraph "DependencyResolver Caches (per healing pass)"
        C1[pom_deps_cache: Dict module→List artifact_id]
        C2[pkg_module_map: Dict package→module]
        C3[type_sig_cache: Dict module→Dict class.member→type]
    end

    DR --> C1
    DR --> C2
    DR --> C3
```

### Integration Points

- **HealingModule constructor**: Accepts optional `project_root: Path` and `group_id: str`. Stores them but does NOT create the resolver yet (lazy init).
- **`heal_parsed_errors` / `heal_compilation_errors`**: On first call, if `project_root` is set and `parent pom.xml` exists, initializes `DependencyResolver`. Passes it to `_heal_missing_import`, `_heal_missing_package`, and `_heal_type_mismatch`.
- **`_heal_missing_import`**: Before calling `_inject_import`, asks the resolver to verify/add POM dependency and resolve the class via the package→module map.
- **`_heal_type_mismatch`**: Before falling back to `enhanced_registry`, asks the resolver to scan dependent module sources for the real type signature.
- **Pass boundary**: After each healing pass completes, `DependencyResolver.reset()` clears all caches.

## Components and Interfaces

### DependencyResolver

```python
class DependencyResolver:
    """Wraps Maven validator functions for dependency-aware healing decisions.
    
    Initialized lazily. All caches are scoped to a single healing pass
    and cleared via reset().
    """

    def __init__(self, project_root: Path, group_id: str):
        """Store project root and group ID. Parse parent POM modules list.
        
        Raises ValueError if parent pom.xml does not exist or cannot be parsed.
        """

    def resolve_import(
        self,
        class_name: str,
        failing_module: str,
        failing_file: Path,
    ) -> Optional[str]:
        """Resolve a class name to a fully-qualified import using the package→module map.
        
        Resolution order:
        1. Build/retrieve cached Package_To_Module_Map
        2. Find all packages containing a file named {class_name}.java
        3. If exactly one candidate → return its FQN
        4. If multiple candidates → prefer candidate whose module is a declared POM dep
        5. If still tied → apply priority heuristic (domain > repository > model > other > service)
        6. If no candidates → return None (caller falls back to file-system scan)
        
        Returns: Fully-qualified class name (e.g. "com.example.domain.Account") or None.
        """

    def ensure_pom_dependency(
        self,
        failing_module: str,
        target_module: str,
    ) -> bool:
        """Ensure failing_module's POM declares a dependency on target_module.
        
        1. If failing_module == target_module → return True (same module, no check needed)
        2. Check cached POM deps for failing_module
        3. If target_module is already declared → return True
        4. If not declared → call _add_dependency_to_pom, update cache, return success
        
        Returns: True if dependency exists or was successfully added, False on failure.
        """

    def extract_type_signature(
        self,
        class_name: str,
        member_name: str,
        failing_module: str,
    ) -> Optional[str]:
        """Extract the type of a field or method return type from dependent module sources.
        
        1. Get declared POM deps for failing_module
        2. For each dependent module, scan/retrieve cached type signatures
        3. Look for class_name.member_name in the cache
        4. Return the type string or None
        """

    def get_module_for_file(self, file_path: Path) -> Optional[str]:
        """Determine which Maven module a file belongs to based on its path."""

    def reset(self) -> None:
        """Clear all cached state (POM deps, package map, type signatures)."""

    # --- Internal / cached ---

    def _get_pom_deps(self, module_name: str) -> List[str]:
        """Return cached POM dependencies for a module, parsing on first access."""

    def _get_package_to_module_map(self) -> Dict[str, str]:
        """Return cached package→module map, building on first access."""

    def _get_type_signatures(self, module_name: str) -> Dict[str, str]:
        """Return cached type signatures for a module, scanning on first access."""

    def _scan_type_signatures(self, module_name: str) -> Dict[str, str]:
        """Parse Java source files in a module to extract field and method type signatures.
        
        Scans src/main/java/**/*.java for:
        - Field declarations: <access> <type> <name>;
        - Method return types: <access> <return_type> <name>(<params>)
        
        Returns dict mapping "ClassName.memberName" → type string.
        """
```

### PostCompilationHealingModule Changes

```python
class PostCompilationHealingModule:
    def __init__(self, enhanced_registry=None, ir_program=None, blueprint=None,
                 project_root: Optional[Path] = None, group_id: Optional[str] = None):
        # ... existing init ...
        self._project_root = project_root
        self._group_id = group_id or ""
        self._dependency_resolver: Optional[DependencyResolver] = None
        self._resolver_init_failed = False  # prevents repeated init attempts

    def _get_resolver(self, project_path: Path) -> Optional[DependencyResolver]:
        """Lazy-initialize the DependencyResolver on first use.
        
        Returns None if:
        - project_root not set
        - no parent pom.xml
        - initialization previously failed
        """

    def _heal_missing_import(self, error, file_path, project_path=None):
        """Enhanced: uses DependencyResolver.resolve_import + ensure_pom_dependency
        before falling back to _discover_import_in_project."""

    def _heal_type_mismatch(self, error, file_path):
        """Enhanced: uses DependencyResolver.extract_type_signature before
        falling back to enhanced_registry."""
```

## Data Models

### DependencyResolver Internal State

```python
@dataclass
class DependencyResolverState:
    """Internal cached state for a single healing pass."""
    project_root: Path
    group_id: str
    module_names: List[str]                          # from parent POM <modules>
    pom_deps_cache: Dict[str, List[str]]             # module_name → [artifact_id, ...]
    pkg_module_map: Optional[Dict[str, str]]         # package_prefix → module_name (built once)
    type_sig_cache: Dict[str, Dict[str, str]]        # module_name → {"Class.member" → "type"}
```

### Type Signature Entry

```python
@dataclass
class TypeSignature:
    """A parsed type signature from a Java source file."""
    class_name: str       # e.g. "AccountRecord"
    member_name: str      # e.g. "accountBalance" or "getAccountBalance"
    member_kind: str      # "field" or "method"
    type_str: str         # e.g. "BigDecimal" or "Optional<Account>"
    module_name: str      # owning Maven module
```

### Resolution Result (internal)

```python
@dataclass
class ImportResolution:
    """Result of a class name resolution attempt."""
    fqn: Optional[str]              # fully-qualified class name
    source_module: Optional[str]    # module that owns the class
    resolution_path: str            # "map_unique" | "map_pom_preferred" | "map_priority" | "fallback_scan" | "jdk_map"
    pom_dependency_added: bool      # True if a POM dep was auto-added
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: POM-aware import resolution correctness

*For any* multi-module Maven project layout and any class name that resolves to a sibling module, the `DependencyResolver` SHALL either confirm the POM dependency already exists or successfully add it before the import is injected. If the POM addition fails, the import SHALL NOT be injected.

**Validates: Requirements 1.1, 1.2, 1.3**

### Property 2: Same-module bypass

*For any* class resolution where the resolved class and the failing file belong to the same Maven module, the `DependencyResolver` SHALL skip the POM dependency check entirely and return `True` from `ensure_pom_dependency`.

**Validates: Requirements 1.6**

### Property 3: Cache-once-per-pass invariant

*For any* sequence of `resolve_import`, `ensure_pom_dependency`, or `extract_type_signature` calls within a single healing pass, the underlying POM parsing (`_parse_pom_dependencies`), package map building (`_build_package_to_module_map`), and source scanning (`_scan_type_signatures`) SHALL each be invoked at most once per unique module name.

**Validates: Requirements 1.7, 2.5, 3.6**

### Property 4: Unique class direct resolution

*For any* `Package_To_Module_Map` where a target class name exists in exactly one package, `resolve_import` SHALL return that package's fully-qualified class name without consulting the priority heuristic or POM dependency preference.

**Validates: Requirements 2.2**

### Property 5: Ambiguous class disambiguation

*For any* class name that exists in multiple packages across modules, `resolve_import` SHALL prefer the candidate whose owning module is a declared POM dependency of the failing module. When multiple candidates are POM dependencies, the priority heuristic (domain > repository > model > other > service) SHALL break the tie.

**Validates: Requirements 2.3, 2.4**

### Property 6: Type signature extraction scoped to POM dependencies

*For any* type mismatch error referencing a class from a dependent module, `extract_type_signature` SHALL only scan modules that are declared POM dependencies of the failing module, and SHALL return the correct type string when a matching field or method declaration exists in those modules.

**Validates: Requirements 3.1, 3.2, 3.5**

### Property 7: Java declaration parsing round-trip

*For any* valid Java field declaration (`<access> <type> <name>;`) or method declaration (`<access> <return_type> <name>(<params>)`), the `_scan_type_signatures` parser SHALL extract the correct type string that matches the declared type in the source.

**Validates: Requirements 3.4**

### Property 8: Reset clears all cached state

*For any* `DependencyResolver` instance that has been used for lookups (populating caches), calling `reset()` SHALL result in all caches (`pom_deps_cache`, `pkg_module_map`, `type_sig_cache`) being empty, and subsequent lookups SHALL re-parse from disk.

**Validates: Requirements 4.7**

## Error Handling

| Scenario | Behavior | Log Level |
|---|---|---|
| No parent `pom.xml` at `project_root` | Resolver not initialized; all healing uses existing behavior | DEBUG |
| Parent POM parse failure (malformed XML) | Resolver init fails; `_resolver_init_failed = True`; existing behavior for entire pass | WARNING |
| `_add_dependency_to_pom` fails (write error, no `</dependencies>` tag) | Import injection skipped for that class; healing continues with next error | WARNING |
| Module source directory missing or empty | Module skipped for type signature scanning; other modules still scanned | DEBUG |
| `_build_package_to_module_map` returns empty map | Fallback to `_discover_import_in_project` file-system scan | DEBUG |
| Class name not found in any module | Fallback to `_JDK_IMPORT_MAP`, then return `None` (no import injected) | DEBUG |
| Type signature not found in any dependent module | Fallback to `enhanced_registry` and regex-based inference | DEBUG |
| `project_root` not provided | All dependency-aware features disabled; zero behavioral change | — |
| Circular dependency detected during POM dep addition | `_add_dependency_to_pom` proceeds (circular deps are a validator concern, not a healing concern) | — |

All errors are caught and logged — the resolver never raises exceptions that would crash the healing pass. The `_resolver_init_failed` flag prevents repeated initialization attempts within the same `PostCompilationHealingModule` instance.

## Testing Strategy

### Property-Based Tests (Hypothesis)

The project uses Python; we will use [Hypothesis](https://hypothesis.readthedocs.io/) for property-based testing with a minimum of 100 iterations per property.

Each property test will be tagged with a comment referencing the design property:
```python
# Feature: dependency-aware-healing, Property 1: POM-aware import resolution correctness
```

**Properties to implement:**

1. **POM-aware import resolution** — Generate random multi-module layouts (module names, POM dep lists, package→module maps). Verify that `ensure_pom_dependency` returns `True` only when the dep exists or was successfully added, and `False` when addition fails.
2. **Same-module bypass** — Generate random (module, file_path) pairs in the same module. Verify `ensure_pom_dependency` returns `True` without calling `_parse_pom_dependencies`.
3. **Cache-once-per-pass** — Generate random sequences of resolver calls. Count underlying parse/scan invocations via mocks. Verify each is called at most once per unique module.
4. **Unique class direct resolution** — Generate random package→module maps with unique class entries. Verify `resolve_import` returns the correct FQN.
5. **Ambiguous class disambiguation** — Generate random maps with duplicate class names across modules, varying POM dep declarations. Verify POM-dep preference and priority tiebreaker.
6. **Type signature extraction scope** — Generate random module layouts with POM deps. Verify only declared-dep modules are scanned.
7. **Java declaration parsing** — Generate random valid Java field/method declarations. Verify extracted type matches the declared type.
8. **Reset clears caches** — Generate random lookup sequences, call `reset()`, verify caches are empty.

### Unit Tests (pytest)

Unit tests cover specific examples, edge cases, and integration points:

- **Edge cases**: No parent POM, empty package map, single-module project, `_add_dependency_to_pom` failure, missing source directories
- **Logging verification**: INFO/WARNING/DEBUG messages contain required fields (artifact ID, module names, resolution path)
- **Backward compatibility**: Verify that `PostCompilationHealingModule` without `project_root` behaves identically to the current implementation
- **Lazy initialization**: Verify resolver is not created at construction time
- **Integration with ErrorCollapser**: Verify that collapsed error groups flow correctly through the dependency-aware healing path
