"""
Dependency-aware healing resolver.

Wraps Maven validator functions (_parse_pom_modules, _parse_pom_dependencies,
_build_package_to_module_map, _add_dependency_to_pom) and exposes them to the
PostCompilationHealingModule for dependency-aware import injection, package→module
resolution, and type-signature extraction.

All caches are scoped to a single healing pass and cleared via reset().
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from core.maven_module_dependency_validator import (
    _add_dependency_to_pom,
    _build_package_to_module_map,
    _module_has_source,
    _parse_pom_dependencies,
    _parse_pom_modules,
    _read_pom_group_id,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------


@dataclass
class TypeSignature:
    """A parsed type signature from a Java source file."""

    class_name: str       # e.g. "AccountRecord"
    member_name: str      # e.g. "accountBalance" or "getAccountBalance"
    member_kind: str      # "field" or "method"
    type_str: str         # e.g. "BigDecimal" or "Optional<Account>"
    module_name: str      # owning Maven module


@dataclass
class ImportResolution:
    """Result of a class-name resolution attempt."""

    fqn: Optional[str]              # fully-qualified class name
    source_module: Optional[str]    # module that owns the class
    resolution_path: str            # "map_unique" | "map_pom_preferred" | "map_priority" | "fallback_scan" | "jdk_map"
    pom_dependency_added: bool      # True if a POM dep was auto-added


@dataclass
class DependencyResolverState:
    """Internal cached state for a single healing pass."""

    project_root: Path
    group_id: str
    module_names: List[str]                                     # from parent POM <modules>
    pom_deps_cache: Dict[str, List[str]] = field(default_factory=dict)   # module → [artifact_id, …]
    pkg_module_map: Optional[Dict[str, str]] = None             # package_prefix → module_name
    type_sig_cache: Dict[str, Dict[str, str]] = field(default_factory=dict)  # module → {"Class.member" → "type"}


# ---------------------------------------------------------------------------
# DependencyResolver
# ---------------------------------------------------------------------------


class DependencyResolver:
    """Wraps Maven validator functions for dependency-aware healing decisions.

    Initialized eagerly — the constructor parses the parent POM modules list
    and raises ``ValueError`` if the parent ``pom.xml`` is missing or
    unparseable.  All per-pass caches are scoped to a
    ``DependencyResolverState`` and cleared via :meth:`reset`.
    """

    def __init__(self, project_root: Path, group_id: str) -> None:
        """Store project root and group ID.  Parse parent POM modules list.

        Raises:
            ValueError: If the parent ``pom.xml`` does not exist or cannot be
                parsed (returns an empty modules list).
        """
        self._project_root = Path(project_root)

        parent_pom = self._project_root / "pom.xml"
        if not parent_pom.is_file():
            raise ValueError(
                f"Parent pom.xml not found at {parent_pom}"
            )

        resolved_gid = (group_id or "").strip()
        if not resolved_gid:
            resolved_gid = (_read_pom_group_id(parent_pom) or "").strip()
        self._group_id = resolved_gid

        module_names = _parse_pom_modules(parent_pom)
        if not module_names:
            raise ValueError(
                f"Parent pom.xml at {parent_pom} contains no <modules> or could not be parsed"
            )

        self._state = DependencyResolverState(
            project_root=self._project_root,
            group_id=self._group_id,
            module_names=module_names,
        )

    # -- public helpers -----------------------------------------------------

    @property
    def state(self) -> DependencyResolverState:
        """Expose internal state (read-only convenience for tests)."""
        return self._state

    def reset(self) -> None:
        """Clear all cached state so the next healing pass starts fresh."""
        self._state.pom_deps_cache.clear()
        self._state.pkg_module_map = None
        self._state.type_sig_cache.clear()

    def get_module_for_file(self, file_path: Path) -> Optional[str]:
        """Determine which Maven module *file_path* belongs to.

        Walks up from *file_path* looking for a path segment that matches one
        of the declared module names.

        Returns:
            The module name, or ``None`` if the file does not belong to any
            known module.
        """
        file_path = Path(file_path)
        parts = file_path.parts
        for part in parts:
            if part in self._state.module_names:
                return part
        return None

    # -- POM dependency caching and verification ----------------------------

    def _get_pom_deps(self, module_name: str) -> List[str]:
        """Return cached POM dependencies for *module_name*, parsing on first access.

        Parses the child POM at ``<project_root>/<module_name>/pom.xml`` using
        ``_parse_pom_dependencies`` and caches the result in
        ``pom_deps_cache``.
        """
        if module_name in self._state.pom_deps_cache:
            return self._state.pom_deps_cache[module_name]

        child_pom_path = self._state.project_root / module_name / "pom.xml"
        try:
            deps = _parse_pom_dependencies(child_pom_path, self._state.group_id)
        except Exception as exc:
            logger.warning(
                "[DependencyResolver] Failed to parse POM deps for module '%s': %s",
                module_name,
                exc,
            )
            deps = []

        self._state.pom_deps_cache[module_name] = deps
        return deps

    def ensure_pom_dependency(
        self,
        failing_module: str,
        target_module: str,
    ) -> bool:
        """Ensure *failing_module*'s POM declares a dependency on *target_module*.

        1. If ``failing_module == target_module`` → return ``True`` immediately
           (same-module bypass — Req 1.6).
        2. If *target_module* has no source code (not yet converted) → return
           ``False`` (adding a dep on an empty module causes Maven
           "Could not find artifact" failures).
        3. Check cached POM deps for *failing_module*.
        4. If *target_module* is already declared → return ``True``.
        5. Otherwise call ``_add_dependency_to_pom``; on success update the
           cache and return ``True``, on failure return ``False``.

        Never raises — all errors are caught and logged.
        """
        # Same-module bypass (Req 1.6)
        if failing_module == target_module:
            return True

        try:
            # Skip unconverted modules — adding a POM dependency on a module
            # with no source code causes Maven "Could not find artifact"
            # because Maven cannot produce a JAR from an empty module.
            if not _module_has_source(self._state.project_root, target_module):
                logger.info(
                    "[DependencyResolver] Skipping POM dependency '%s' → '%s': "
                    "target module has no source code (not yet converted)",
                    failing_module,
                    target_module,
                )
                return False

            deps = self._get_pom_deps(failing_module)

            if target_module in deps:
                return True

            # Attempt to add the missing dependency
            pom_path = self._state.project_root / failing_module / "pom.xml"
            added = _add_dependency_to_pom(pom_path, self._state.group_id, target_module)

            if added:
                # Update cache so subsequent calls within this pass see it
                self._state.pom_deps_cache[failing_module].append(target_module)
                logger.info(
                    "[DependencyResolver] Added POM dependency: module '%s' → artifact '%s' (pom: %s)",
                    failing_module,
                    target_module,
                    pom_path.name,
                )
                return True

            logger.warning(
                "[DependencyResolver] Failed to add POM dependency: module '%s' → target '%s'",
                failing_module,
                target_module,
            )
            return False

        except Exception as exc:
            logger.warning(
                "[DependencyResolver] Error ensuring POM dependency '%s' → '%s': %s",
                failing_module,
                target_module,
                exc,
            )
            return False

    # -- package→module map caching -----------------------------------------

    # Priority heuristic keywords, highest priority first.
    _PRIORITY_KEYWORDS: list[str] = [
        "domain",
        "repository",
        "model",
        "other",
        "service",
    ]

    def _get_package_to_module_map(self) -> Dict[str, str]:
        """Return cached package→module map, building on first access.

        Calls ``_build_package_to_module_map`` from the Maven validator
        with the project root and module names, then caches the result in
        ``state.pkg_module_map``.
        """
        if self._state.pkg_module_map is not None:
            return self._state.pkg_module_map

        self._state.pkg_module_map = _build_package_to_module_map(
            self._state.project_root,
            self._state.module_names,
        )
        return self._state.pkg_module_map

    def _priority_rank(self, module_name: str) -> int:
        """Return a priority rank for *module_name* based on keyword matching.

        Lower rank = higher priority.  If no keyword matches, returns a
        value higher than any keyword index (i.e. lowest priority).
        """
        lower = module_name.lower()
        for idx, keyword in enumerate(self._PRIORITY_KEYWORDS):
            if keyword in lower:
                return idx
        return len(self._PRIORITY_KEYWORDS)  # lower than "service"

    def _resolution_sort_key(
        self,
        candidate: tuple[str, str],
        failing_module: str,
    ) -> tuple[int, int, str, str]:
        """Deterministic sort key for ambiguous import candidates.

        Order:
        1. Keyword priority (domain > repository > model > other > service)
        2. Prefer the failing module when priorities tie
        3. Module name
        4. Package name

        The latter fields make tie-breaking deterministic across runs even if
        the package map was built in a different iteration order.
        """
        package, module = candidate
        return (
            self._priority_rank(module),
            0 if module == failing_module else 1,
            module,
            package,
        )

    # -- import resolution --------------------------------------------------

    def resolve_import(
        self,
        class_name: str,
        failing_module: str,
        failing_file: Path,
    ) -> Optional[ImportResolution]:
        """Resolve *class_name* to a fully-qualified import using the
        package→module map.

        Resolution order:
        1. Build/retrieve cached Package_To_Module_Map.
        2. Find all packages containing a file named ``{class_name}.java``.
        3. If exactly one candidate → return its FQN (``resolution_path="map_unique"``).
        4. If multiple candidates → prefer candidate whose module is a
           declared POM dependency of *failing_module*.
        5. If still tied → apply priority heuristic
           (domain > repository > model > other > service).
        6. If no candidates → return ``None`` (caller falls back to
           file-system scan).

        Returns:
            An :class:`ImportResolution` or ``None``.
        """
        pkg_map = self._get_package_to_module_map()

        # Collect candidates: (package, module) where {class_name}.java exists
        candidates: list[tuple[str, str]] = []
        for package, module in pkg_map.items():
            package_path = package.replace(".", "/")
            java_file = (
                self._state.project_root
                / module
                / "src"
                / "main"
                / "java"
                / package_path
                / f"{class_name}.java"
            )
            if java_file.is_file():
                candidates.append((package, module))

        if not candidates:
            logger.debug(
                "[DependencyResolver] resolve_import: no candidates found for class '%s'",
                class_name,
            )
            return None

        # --- Unique match ---
        if len(candidates) == 1:
            pkg, mod = candidates[0]
            fqn = f"{pkg}.{class_name}"
            logger.debug(
                "[DependencyResolver] resolve_import: unique match for '%s' → %s (module=%s, path=map_unique)",
                class_name,
                fqn,
                mod,
            )
            return ImportResolution(
                fqn=fqn,
                source_module=mod,
                resolution_path="map_unique",
                pom_dependency_added=False,
            )

        # --- Multiple candidates: prefer POM-dep modules ---
        pom_deps = self._get_pom_deps(failing_module)
        pom_candidates = [
            (pkg, mod) for pkg, mod in candidates if mod in pom_deps
        ]

        if len(pom_candidates) == 1:
            pkg, mod = pom_candidates[0]
            fqn = f"{pkg}.{class_name}"
            logger.info(
                "[DependencyResolver] resolve_import: ambiguous class '%s' resolved via POM-dep preference → %s "
                "(module=%s, path=map_pom_preferred, all_candidates=%s, chosen=%s)",
                class_name,
                fqn,
                mod,
                [(p, m) for p, m in candidates],
                (pkg, mod),
            )
            return ImportResolution(
                fqn=fqn,
                source_module=mod,
                resolution_path="map_pom_preferred",
                pom_dependency_added=False,
            )

        # --- Still tied: apply priority heuristic ---
        # Use POM-filtered candidates if any, otherwise all candidates
        pool = pom_candidates if pom_candidates else candidates
        pool_sorted = sorted(
            pool,
            key=lambda pm: self._resolution_sort_key(pm, failing_module),
        )
        pkg, mod = pool_sorted[0]
        fqn = f"{pkg}.{class_name}"
        logger.info(
            "[DependencyResolver] resolve_import: ambiguous class '%s' resolved via priority heuristic → %s "
            "(module=%s, path=map_priority, all_candidates=%s, chosen=%s)",
            class_name,
            fqn,
            mod,
            [(p, m) for p, m in pool],
            (pkg, mod),
        )
        return ImportResolution(
            fqn=fqn,
            source_module=mod,
            resolution_path="map_priority",
            pom_dependency_added=False,
        )

    # -- type signature scanning --------------------------------------------

    # Regex for field declarations: <access> <type> <name>;
    _FIELD_RE = re.compile(
        r"(?:public|private|protected)\s+"  # access modifier
        r"(\w+(?:<[^>]+>)?)\s+"             # type (with optional generics)
        r"(\w+)\s*;",                       # field name followed by semicolon
    )

    # Regex for method return types: <access> <return_type> <name>(
    _METHOD_RE = re.compile(
        r"(?:public|private|protected)\s+"  # access modifier
        r"(\w+(?:<[^>]+>)?)\s+"             # return type (with optional generics)
        r"(\w+)\s*\(",                      # method name followed by open paren
    )

    def _scan_type_signatures(self, module_name: str) -> Dict[str, str]:
        """Parse Java source files in *module_name* to extract type signatures.

        Scans ``project_root/{module_name}/src/main/java/**/*.java`` for:
        - Field declarations: ``<access> <type> <name>;``
        - Method return types: ``<access> <return_type> <name>(``

        Returns:
            Dict mapping ``"ClassName.memberName"`` → type string.
            Empty dict if the source directory is missing or empty.
        """
        src_dir = (
            self._state.project_root / module_name / "src" / "main" / "java"
        )

        if not src_dir.is_dir():
            logger.debug(
                "[DependencyResolver] _scan_type_signatures: source directory missing for module '%s': %s",
                module_name,
                src_dir,
            )
            return {}

        java_files = list(src_dir.rglob("*.java"))
        if not java_files:
            logger.debug(
                "[DependencyResolver] _scan_type_signatures: no Java files found in module '%s': %s",
                module_name,
                src_dir,
            )
            return {}

        signatures: Dict[str, str] = {}

        for java_file in java_files:
            # Extract class name from filename (e.g. "Account" from "Account.java")
            file_class_name = java_file.stem

            try:
                source = java_file.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                logger.debug(
                    "[DependencyResolver] _scan_type_signatures: failed to read '%s': %s",
                    java_file,
                    exc,
                )
                continue

            # Extract field declarations
            for match in self._FIELD_RE.finditer(source):
                type_str = match.group(1)
                field_name = match.group(2)
                key = f"{file_class_name}.{field_name}"
                signatures[key] = type_str

            # Extract method return types
            for match in self._METHOD_RE.finditer(source):
                return_type = match.group(1)
                method_name = match.group(2)
                key = f"{file_class_name}.{method_name}"
                signatures[key] = return_type

        return signatures

    def _get_type_signatures(self, module_name: str) -> Dict[str, str]:
        """Return cached type signatures for *module_name*, scanning on first access.

        Calls :meth:`_scan_type_signatures` on cache miss and stores the
        result in ``state.type_sig_cache``.
        """
        if module_name in self._state.type_sig_cache:
            return self._state.type_sig_cache[module_name]

        sigs = self._scan_type_signatures(module_name)
        self._state.type_sig_cache[module_name] = sigs
        return sigs

    def extract_type_signature(
        self,
        class_name: str,
        member_name: str,
        failing_module: str,
    ) -> Optional[TypeSignature]:
        """Extract the type of a field or method return from dependent modules.

        Only scans modules that are declared POM dependencies of
        *failing_module* (Req 3.5).  Returns the first matching
        ``TypeSignature`` or ``None``.

        Never raises — all errors are caught and logged.
        """
        try:
            dep_modules = self._get_pom_deps(failing_module)

            lookup_key = f"{class_name}.{member_name}"

            for dep_module in dep_modules:
                sigs = self._get_type_signatures(dep_module)
                if lookup_key in sigs:
                    type_str = sigs[lookup_key]

                    # Determine member kind: if the key also appears in the
                    # field regex results we call it "field", otherwise "method".
                    # We re-check by looking for the semicolon pattern in the
                    # cached signatures — but since we store both fields and
                    # methods in the same dict, we use a simple heuristic:
                    # scan the source again is expensive, so we check if the
                    # member_name starts with a verb-like prefix for methods.
                    member_kind = "method" if member_name.startswith(
                        ("get", "set", "is", "has", "find", "create", "delete",
                         "update", "add", "remove", "to", "from", "parse",
                         "build", "calculate", "compute", "process")
                    ) else "field"

                    logger.debug(
                        "[DependencyResolver] extract_type_signature: found %s '%s.%s' → '%s' "
                        "in module '%s'",
                        member_kind,
                        class_name,
                        member_name,
                        type_str,
                        dep_module,
                    )

                    return TypeSignature(
                        class_name=class_name,
                        member_name=member_name,
                        member_kind=member_kind,
                        type_str=type_str,
                        module_name=dep_module,
                    )

            return None

        except Exception as exc:
            logger.warning(
                "[DependencyResolver] Error extracting type signature for '%s.%s' "
                "(failing_module='%s'): %s",
                class_name,
                member_name,
                failing_module,
                exc,
            )
            return None
