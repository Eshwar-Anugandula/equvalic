"""
Property-based tests for DependencyResolver using Hypothesis.

# Feature: dependency-aware-healing, Property 1: POM-aware import resolution correctness
# Feature: dependency-aware-healing, Property 2: Same-module bypass
# Feature: dependency-aware-healing, Property 6: Type signature extraction scoped to POM dependencies
# Feature: dependency-aware-healing, Property 7: Java declaration parsing round-trip
# Feature: dependency-aware-healing, Property 8: Reset clears all cached state
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from core.dependency_resolver import DependencyResolver


# ── Strategies ────────────────────────────────────────────────────────

# Maven-style module names (lowercase, hyphens allowed)
_module_name = st.from_regex(r"[a-z][a-z0-9\-]{0,15}", fullmatch=True)

# Java-style package prefixes  e.g. "com.example.domain"
_java_package = st.from_regex(
    r"[a-z][a-z0-9]{0,8}(\.[a-z][a-z0-9]{0,8}){0,3}", fullmatch=True
)

# Java-style identifiers for class/member names
_java_ident = st.from_regex(r"[A-Z][a-zA-Z0-9]{0,15}", fullmatch=True)

# Simple Java type strings
_java_type = st.from_regex(r"[A-Z][a-zA-Z0-9]{0,10}", fullmatch=True)

# Artifact IDs (similar to module names)
_artifact_id = st.from_regex(r"[a-z][a-z0-9\-]{0,15}", fullmatch=True)


# ── Helpers ───────────────────────────────────────────────────────────

def _make_resolver(module_names: list[str]) -> DependencyResolver:
    """Create a DependencyResolver with mocked filesystem.

    Patches ``_parse_pom_modules`` to return *module_names* and
    ``Path.is_file`` to pretend the parent ``pom.xml`` exists.
    """
    with patch(
        "core.dependency_resolver._parse_pom_modules",
        return_value=module_names,
    ), patch.object(Path, "is_file", return_value=True):
        return DependencyResolver(
            project_root=Path("/fake/project"),
            group_id="com.example",
        )


# ── Property 8: Reset clears all cached state ────────────────────────
# **Validates: Requirements 4.7**
#
# For any DependencyResolver instance that has been used for lookups
# (populating caches), calling reset() SHALL result in all caches
# (pom_deps_cache, pkg_module_map, type_sig_cache) being empty.


@given(
    module_names=st.lists(_module_name, min_size=1, max_size=8, unique=True),
    pom_deps=st.dictionaries(
        keys=_module_name,
        values=st.lists(_artifact_id, min_size=0, max_size=5),
        min_size=0,
        max_size=5,
    ),
    pkg_map=st.dictionaries(
        keys=_java_package,
        values=_module_name,
        min_size=0,
        max_size=5,
    ),
    type_sigs=st.dictionaries(
        keys=_module_name,
        values=st.dictionaries(
            keys=st.tuples(_java_ident, _java_ident).map(
                lambda t: f"{t[0]}.{t[1]}"
            ),
            values=_java_type,
            min_size=0,
            max_size=5,
        ),
        min_size=0,
        max_size=5,
    ),
)
@settings(max_examples=100)
def test_reset_clears_all_cached_state(
    module_names, pom_deps, pkg_map, type_sigs
):
    """
    # Feature: dependency-aware-healing, Property 8: Reset clears all cached state

    Populate all three caches with random data, call reset(), and verify
    every cache is empty afterwards.

    **Validates: Requirements 4.7**
    """
    resolver = _make_resolver(module_names)

    # Populate caches with random data
    resolver.state.pom_deps_cache.update(pom_deps)
    resolver.state.pkg_module_map = pkg_map if pkg_map else {"dummy.pkg": "dummy-mod"}
    resolver.state.type_sig_cache.update(type_sigs)

    # Sanity: at least pkg_module_map is non-None before reset
    assert resolver.state.pkg_module_map is not None

    # Act
    resolver.reset()

    # Assert all caches are empty
    assert resolver.state.pom_deps_cache == {}, (
        f"pom_deps_cache not empty after reset: {resolver.state.pom_deps_cache}"
    )
    assert resolver.state.pkg_module_map is None, (
        f"pkg_module_map not None after reset: {resolver.state.pkg_module_map}"
    )
    assert resolver.state.type_sig_cache == {}, (
        f"type_sig_cache not empty after reset: {resolver.state.type_sig_cache}"
    )


# ── Property 2: Same-module bypass ────────────────────────────────────
# **Validates: Requirements 1.6**
#
# For any class resolution where the resolved class and the failing file
# belong to the same Maven module, the DependencyResolver SHALL skip the
# POM dependency check entirely and return True from ensure_pom_dependency.


@given(
    module_name=_module_name,
)
@settings(max_examples=100)
def test_same_module_bypass(module_name):
    """
    # Feature: dependency-aware-healing, Property 2: Same-module bypass

    When failing_module == target_module, ensure_pom_dependency must return
    True immediately without ever calling _parse_pom_dependencies.

    **Validates: Requirements 1.6**
    """
    resolver = _make_resolver([module_name])

    with patch(
        "core.dependency_resolver._parse_pom_dependencies",
    ) as mock_parse:
        result = resolver.ensure_pom_dependency(module_name, module_name)

    # Same-module must always return True
    assert result is True, (
        f"ensure_pom_dependency({module_name!r}, {module_name!r}) returned {result}, expected True"
    )

    # _parse_pom_dependencies must NOT have been called (bypass)
    mock_parse.assert_not_called()


# ── Property 1: POM-aware import resolution correctness ───────────────
# **Validates: Requirements 1.1, 1.2, 1.3**
#
# For any multi-module Maven project layout and any class name that
# resolves to a sibling module, the DependencyResolver SHALL either
# confirm the POM dependency already exists or successfully add it
# before the import is injected.  If the POM addition fails, the import
# SHALL NOT be injected.


@given(
    data=st.data(),
    existing_deps=st.lists(_artifact_id, min_size=0, max_size=6, unique=True),
    add_succeeds=st.booleans(),
)
@settings(max_examples=100)
def test_pom_aware_import_resolution_correctness(data, existing_deps, add_succeeds):
    """
    # Feature: dependency-aware-healing, Property 1: POM-aware import resolution correctness

    Generate random multi-module layouts with POM dep lists; verify
    ``ensure_pom_dependency`` returns ``True`` only when dep exists or
    was added, ``False`` when addition fails.

    **Validates: Requirements 1.1, 1.2, 1.3**
    """
    # Generate at least 2 unique module names
    module_names = data.draw(
        st.lists(_module_name, min_size=2, max_size=8, unique=True),
        label="module_names",
    )

    failing_module = data.draw(st.sampled_from(module_names), label="failing_module")
    target_module = data.draw(
        st.sampled_from([m for m in module_names if m != failing_module]),
        label="target_module",
    )

    resolver = _make_resolver(module_names)

    with patch(
        "core.dependency_resolver._module_has_source",
        return_value=True,
    ), patch(
        "core.dependency_resolver._parse_pom_dependencies",
        return_value=list(existing_deps),
    ), patch(
        "core.dependency_resolver._add_dependency_to_pom",
        return_value=add_succeeds,
    ) as mock_add:
        result = resolver.ensure_pom_dependency(failing_module, target_module)

    if target_module in existing_deps:
        # Dep already declared → must return True, no add attempt
        assert result is True, (
            f"ensure_pom_dependency returned {result} but target_module "
            f"{target_module!r} is already in existing_deps {existing_deps}"
        )
        mock_add.assert_not_called()
    elif add_succeeds:
        # Dep missing but addition succeeded → must return True
        assert result is True, (
            f"ensure_pom_dependency returned {result} but _add_dependency_to_pom "
            f"succeeded (add_succeeds=True)"
        )
    else:
        # Dep missing and addition failed → must return False
        assert result is False, (
            f"ensure_pom_dependency returned {result} but _add_dependency_to_pom "
            f"failed (add_succeeds=False)"
        )


# ── Property 3: Cache-once-per-pass invariant ─────────────────────────
# **Validates: Requirements 1.7, 2.5, 3.6**
#
# For any sequence of ensure_pom_dependency calls within a single healing
# pass, the underlying _parse_pom_dependencies SHALL be invoked at most
# once per unique failing_module name.
#
# Note: resolve_import and extract_type_signature are stubs, so this test
# covers only the _get_pom_deps caching path for now.  The property will
# be extended when those methods are implemented.


@given(
    data=st.data(),
    module_names=st.lists(_module_name, min_size=2, max_size=8, unique=True),
)
@settings(max_examples=100)
def test_cache_once_per_pass_invariant(data, module_names):
    """
    # Feature: dependency-aware-healing, Property 3: Cache-once-per-pass invariant

    Generate random sequences of (failing_module, target_module) calls to
    ``ensure_pom_dependency``.  Count how many times
    ``_parse_pom_dependencies`` is invoked per unique failing_module.
    Assert that each unique failing_module triggers at most one parse call.

    **Validates: Requirements 1.7, 2.5, 3.6**
    """
    resolver = _make_resolver(module_names)

    # Draw a random call sequence — each call is a (failing, target) pair
    # where failing != target (same-module bypasses POM parsing entirely).
    call_sequence = data.draw(
        st.lists(
            st.tuples(
                st.sampled_from(module_names),
                st.sampled_from(module_names),
            ).filter(lambda pair: pair[0] != pair[1]),
            min_size=2,
            max_size=20,
        ),
        label="call_sequence",
    )

    # Track per-module call counts for _parse_pom_dependencies
    parse_call_modules: list[str] = []

    original_parse = None

    def tracking_parse(pom_path, group_id):
        """Wrapper that records which module's POM was parsed."""
        # Extract module name from the pom path: /fake/project/<module>/pom.xml
        module = pom_path.parent.name
        parse_call_modules.append(module)
        return []  # return empty deps so it always tries _add_dependency_to_pom

    with patch(
        "core.dependency_resolver._module_has_source",
        return_value=True,
    ), patch(
        "core.dependency_resolver._parse_pom_dependencies",
        side_effect=tracking_parse,
    ), patch(
        "core.dependency_resolver._add_dependency_to_pom",
        return_value=True,
    ):
        for failing_module, target_module in call_sequence:
            resolver.ensure_pom_dependency(failing_module, target_module)

    # Count how many times each unique failing_module triggered a parse
    from collections import Counter

    parse_counts = Counter(parse_call_modules)

    for module, count in parse_counts.items():
        assert count <= 1, (
            f"_parse_pom_dependencies was called {count} times for module "
            f"{module!r}, expected at most 1.  "
            f"Call sequence: {call_sequence}"
        )


# ── Property 4: Unique class direct resolution ────────────────────────
# **Validates: Requirements 2.2**
#
# For any Package_To_Module_Map where a target class name exists in
# exactly one package, resolve_import SHALL return that package's
# fully-qualified class name without consulting the priority heuristic
# or POM dependency preference.


@given(
    data=st.data(),
    module_names=st.lists(_module_name, min_size=1, max_size=8, unique=True),
)
@settings(max_examples=100)
def test_unique_class_direct_resolution(data, module_names):
    """
    # Feature: dependency-aware-healing, Property 4: Unique class direct resolution

    Generate a random package→module map where exactly one package owns
    the target class file.  Verify ``resolve_import`` returns the correct
    FQN with ``resolution_path="map_unique"`` and the correct
    ``source_module``, without consulting the priority heuristic.

    **Validates: Requirements 2.2**
    """
    # Build a package→module map: each package maps to one of the modules
    pkg_map = data.draw(
        st.dictionaries(
            keys=_java_package,
            values=st.sampled_from(module_names),
            min_size=1,
            max_size=10,
        ),
        label="pkg_map",
    )

    # Pick exactly one package to "own" the class
    owning_package = data.draw(
        st.sampled_from(sorted(pkg_map.keys())),
        label="owning_package",
    )
    owning_module = pkg_map[owning_package]

    # Generate a Java class name (uppercase start)
    class_name = data.draw(_java_ident, label="class_name")

    # Pick a failing module different from owning_module if possible,
    # otherwise just use the same one (the test is about uniqueness, not
    # cross-module resolution).
    other_modules = [m for m in module_names if m != owning_module]
    failing_module = data.draw(
        st.sampled_from(other_modules) if other_modules else st.just(owning_module),
        label="failing_module",
    )

    resolver = _make_resolver(module_names)

    # Build the expected path that resolve_import will construct for the
    # owning package so we can make is_file return True only for it.
    owning_pkg_path = owning_package.replace(".", "/")
    expected_java_file = (
        resolver.state.project_root
        / owning_module
        / "src"
        / "main"
        / "java"
        / owning_pkg_path
        / f"{class_name}.java"
    )

    def _fake_is_file(path_self):
        """Return True only for the owning package's class file."""
        return path_self == expected_java_file

    # Mock _build_package_to_module_map to return our generated map
    with patch(
        "core.dependency_resolver._build_package_to_module_map",
        return_value=dict(pkg_map),
    ), patch.object(
        Path,
        "is_file",
        _fake_is_file,
    ):
        result = resolver.resolve_import(
            class_name, failing_module, Path("/fake/project/some/File.java")
        )

    # Assert
    assert result is not None, (
        f"resolve_import returned None for class '{class_name}' but package "
        f"'{owning_package}' in module '{owning_module}' should have matched"
    )
    expected_fqn = f"{owning_package}.{class_name}"
    assert result.fqn == expected_fqn, (
        f"Expected FQN '{expected_fqn}', got '{result.fqn}'"
    )
    assert result.resolution_path == "map_unique", (
        f"Expected resolution_path='map_unique', got '{result.resolution_path}'"
    )
    assert result.source_module == owning_module, (
        f"Expected source_module='{owning_module}', got '{result.source_module}'"
    )


# ── Property 5: Ambiguous class disambiguation ────────────────────────
# **Validates: Requirements 2.3, 2.4**
#
# For any class name that exists in multiple packages across modules,
# resolve_import SHALL prefer the candidate whose owning module is a
# declared POM dependency of the failing module.  When multiple
# candidates are POM dependencies, the priority heuristic
# (domain > repository > model > other > service) SHALL break the tie.


# Priority keywords used by _priority_rank, ordered highest→lowest priority.
_PRIORITY_KEYWORDS = ["domain", "repository", "model", "other", "service"]


@given(data=st.data())
@settings(max_examples=100)
def test_ambiguous_class_disambiguation(data):
    """
    # Feature: dependency-aware-healing, Property 5: Ambiguous class disambiguation

    Generate random maps with duplicate class names across modules,
    varying POM dep declarations; verify POM-dep preference and priority
    tiebreaker.

    **Validates: Requirements 2.3, 2.4**
    """
    # --- Generate at least 2 unique module names ---
    module_names = data.draw(
        st.lists(_module_name, min_size=2, max_size=8, unique=True),
        label="module_names",
    )

    # --- Generate at least 2 unique packages, each mapped to a different module ---
    # We need at least 2 candidate (package, module) pairs with distinct modules
    # to create ambiguity.
    available_modules = list(module_names)
    num_candidates = data.draw(
        st.integers(min_value=2, max_value=min(len(available_modules), 5)),
        label="num_candidates",
    )
    # Pick distinct modules for each candidate package
    candidate_modules = data.draw(
        st.lists(
            st.sampled_from(available_modules),
            min_size=num_candidates,
            max_size=num_candidates,
            unique=True,
        ),
        label="candidate_modules",
    )
    # Generate a unique package name for each candidate module
    candidate_packages = data.draw(
        st.lists(
            _java_package,
            min_size=num_candidates,
            max_size=num_candidates,
            unique=True,
        ),
        label="candidate_packages",
    )

    # Build the package→module map from candidates
    pkg_map = {
        pkg: mod for pkg, mod in zip(candidate_packages, candidate_modules)
    }

    # Generate a class name and a failing_module that is NOT one of the candidate modules
    class_name = data.draw(_java_ident, label="class_name")
    non_candidate_modules = [m for m in module_names if m not in candidate_modules]
    failing_module = data.draw(
        st.sampled_from(non_candidate_modules) if non_candidate_modules
        else st.just(module_names[0]),
        label="failing_module",
    )

    # --- Draw a subset of candidate modules that are POM deps of failing_module ---
    pom_dep_subset = data.draw(
        st.lists(
            st.sampled_from(candidate_modules),
            min_size=0,
            max_size=len(candidate_modules),
            unique=True,
        ),
        label="pom_dep_subset",
    )

    # --- Create resolver ---
    resolver = _make_resolver(module_names)

    # --- Build set of expected java file paths (ALL candidates have the class) ---
    candidate_java_files = set()
    for pkg, mod in zip(candidate_packages, candidate_modules):
        pkg_path = pkg.replace(".", "/")
        java_file = (
            resolver.state.project_root
            / mod
            / "src"
            / "main"
            / "java"
            / pkg_path
            / f"{class_name}.java"
        )
        candidate_java_files.add(java_file)

    def _fake_is_file(path_self):
        """Return True for ALL candidate package class files (creating ambiguity)."""
        return path_self in candidate_java_files

    # --- Compute expected result ---
    # Determine which candidates are POM deps
    pom_candidates = [
        (pkg, mod)
        for pkg, mod in zip(candidate_packages, candidate_modules)
        if mod in pom_dep_subset
    ]

    def _priority_rank(mod_name: str) -> int:
        lower = mod_name.lower()
        for idx, keyword in enumerate(_PRIORITY_KEYWORDS):
            if keyword in lower:
                return idx
        return len(_PRIORITY_KEYWORDS)

    if len(pom_candidates) == 1:
        expected_path = "map_pom_preferred"
        expected_pkg, expected_mod = pom_candidates[0]
    elif len(pom_candidates) > 1:
        expected_path = "map_priority"
        # Priority heuristic on POM-dep candidates only
        sorted_pom = sorted(pom_candidates, key=lambda pm: _priority_rank(pm[1]))
        expected_pkg, expected_mod = sorted_pom[0]
    else:
        expected_path = "map_priority"
        # Priority heuristic on ALL candidates
        all_sorted = sorted(
            list(zip(candidate_packages, candidate_modules)),
            key=lambda pm: _priority_rank(pm[1]),
        )
        expected_pkg, expected_mod = all_sorted[0]

    expected_fqn = f"{expected_pkg}.{class_name}"

    # --- Execute ---
    with patch(
        "core.dependency_resolver._build_package_to_module_map",
        return_value=dict(pkg_map),
    ), patch.object(
        Path,
        "is_file",
        _fake_is_file,
    ), patch(
        "core.dependency_resolver._parse_pom_dependencies",
        return_value=list(pom_dep_subset),
    ):
        result = resolver.resolve_import(
            class_name, failing_module, Path("/fake/project/some/File.java")
        )

    # --- Assert ---
    assert result is not None, (
        f"resolve_import returned None for class '{class_name}' but "
        f"{num_candidates} candidates should have matched"
    )
    assert result.resolution_path == expected_path, (
        f"Expected resolution_path='{expected_path}', got '{result.resolution_path}'. "
        f"pom_dep_subset={pom_dep_subset}, candidate_modules={candidate_modules}"
    )
    assert result.fqn == expected_fqn, (
        f"Expected FQN '{expected_fqn}', got '{result.fqn}'. "
        f"resolution_path={result.resolution_path}"
    )
    assert result.source_module == expected_mod, (
        f"Expected source_module='{expected_mod}', got '{result.source_module}'"
    )


# ── Property 7: Java declaration parsing round-trip ───────────────────
# **Validates: Requirements 3.4**
#
# For any valid Java field declaration (<access> <type> <name>;) or
# method declaration (<access> <return_type> <name>(<params>)), the
# _scan_type_signatures parser SHALL extract the correct type string
# that matches the declared type in the source.


# Strategies for Property 7

# Java class name: uppercase start, alphanumeric
_java_class_name = st.from_regex(r"[A-Z][a-zA-Z0-9]{1,12}", fullmatch=True)

# Java field/method name: lowercase start, alphanumeric
_java_member_name = st.from_regex(r"[a-z][a-zA-Z0-9]{1,12}", fullmatch=True)

# Simple type (no generics): uppercase start, alphanumeric
_simple_type = st.from_regex(r"[A-Z][a-zA-Z0-9]{1,10}", fullmatch=True)

# Generic type parameter (inside angle brackets): uppercase start, alphanumeric
_generic_param = st.from_regex(r"[A-Z][a-zA-Z0-9]{1,8}", fullmatch=True)

# Type name: either simple like "String" or generic like "List<String>"
_java_type_name = st.one_of(
    _simple_type,
    st.tuples(_simple_type, _generic_param).map(lambda t: f"{t[0]}<{t[1]}>"),
)

# Access modifier
_access_modifier = st.sampled_from(["public", "private", "protected"])

# Module name for the temp directory
_prop7_module_name = st.from_regex(r"[a-z][a-z0-9]{2,10}", fullmatch=True)


@given(
    data=st.data(),
    class_name=_java_class_name,
    access=_access_modifier,
    module_name=_prop7_module_name,
)
@settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_java_declaration_parsing_round_trip(tmp_path, data, class_name, access, module_name):
    """
    # Feature: dependency-aware-healing, Property 7: Java declaration parsing round-trip

    Generate random valid Java field/method declarations; verify extracted
    type matches the declared type.

    **Validates: Requirements 3.4**
    """
    import tempfile

    # Each Hypothesis example gets its own temp directory to avoid
    # cross-contamination (tmp_path is shared across examples).
    project_root = Path(tempfile.mkdtemp(dir=tmp_path))

    # Draw field and method components
    field_name = data.draw(_java_member_name, label="field_name")
    field_type = data.draw(_java_type_name, label="field_type")
    # Ensure method_name differs from field_name to avoid dict key collision
    # (both field and method signatures share the same "ClassName.memberName" key)
    method_name = data.draw(
        _java_member_name.filter(lambda n: n != field_name),
        label="method_name",
    )
    method_return_type = data.draw(_java_type_name, label="method_return_type")

    # Build the Java source file with both a field and a method declaration
    java_source = (
        f"public class {class_name} {{\n"
        f"    {access} {field_type} {field_name};\n"
        f"    {access} {method_return_type} {method_name}() {{\n"
        f"        return null;\n"
        f"    }}\n"
        f"}}\n"
    )

    # Create the directory structure: {project_root}/{module_name}/src/main/java/{ClassName}.java
    src_dir = project_root / module_name / "src" / "main" / "java"
    src_dir.mkdir(parents=True, exist_ok=True)
    java_file = src_dir / f"{class_name}.java"
    java_file.write_text(java_source, encoding="utf-8")

    # Create a minimal parent pom.xml so DependencyResolver can initialize
    parent_pom = project_root / "pom.xml"
    parent_pom.write_text(
        f"<project>\n"
        f"  <modules>\n"
        f"    <module>{module_name}</module>\n"
        f"  </modules>\n"
        f"</project>\n",
        encoding="utf-8",
    )

    # Create the DependencyResolver pointing at project_root
    resolver = DependencyResolver(project_root=project_root, group_id="com.test")

    # Call _scan_type_signatures for the module
    signatures = resolver._scan_type_signatures(module_name)

    # Verify field type extraction
    field_key = f"{class_name}.{field_name}"
    assert field_key in signatures, (
        f"Field key '{field_key}' not found in signatures {signatures}. "
        f"Source:\n{java_source}"
    )
    assert signatures[field_key] == field_type, (
        f"Field type mismatch for '{field_key}': "
        f"expected '{field_type}', got '{signatures[field_key]}'"
    )

    # Verify method return type extraction
    method_key = f"{class_name}.{method_name}"
    assert method_key in signatures, (
        f"Method key '{method_key}' not found in signatures {signatures}. "
        f"Source:\n{java_source}"
    )
    assert signatures[method_key] == method_return_type, (
        f"Method return type mismatch for '{method_key}': "
        f"expected '{method_return_type}', got '{signatures[method_key]}'"
    )


# ── Property 6: Type signature extraction scoped to POM dependencies ──
# **Validates: Requirements 3.1, 3.2, 3.5**
#
# For any type mismatch error referencing a class from a dependent module,
# extract_type_signature SHALL only scan modules that are declared POM
# dependencies of the failing module, and SHALL return the correct type
# string when a matching field or method declaration exists in those modules.


@given(
    data=st.data(),
    class_name=_java_class_name,
    member_name=_java_member_name,
    field_type=_simple_type,
    access=_access_modifier,
)
@settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_type_signature_extraction_scoped_to_pom_deps(
    tmp_path, data, class_name, member_name, field_type, access
):
    """
    # Feature: dependency-aware-healing, Property 6: Type signature extraction scoped to POM dependencies

    Generate random module layouts with POM deps; verify only declared-dep
    modules are scanned (appear in type_sig_cache) and non-dep modules are
    NOT scanned (not in type_sig_cache).  When the class.member exists in a
    dep module, the correct TypeSignature is returned.

    **Validates: Requirements 3.1, 3.2, 3.5**
    """
    import tempfile

    # Each Hypothesis example gets its own temp directory
    project_root = Path(tempfile.mkdtemp(dir=tmp_path))

    # Generate at least 3 unique module names
    all_modules = data.draw(
        st.lists(
            st.from_regex(r"[a-z][a-z0-9]{2,10}", fullmatch=True),
            min_size=3,
            max_size=8,
            unique=True,
        ),
        label="all_modules",
    )

    # Pick a failing module
    failing_module = data.draw(
        st.sampled_from(all_modules),
        label="failing_module",
    )

    # Pick a non-empty subset of OTHER modules as POM deps of failing_module
    other_modules = [m for m in all_modules if m != failing_module]
    dep_modules = data.draw(
        st.lists(
            st.sampled_from(other_modules),
            min_size=1,
            max_size=len(other_modules),
            unique=True,
        ),
        label="dep_modules",
    )

    non_dep_modules = [m for m in other_modules if m not in dep_modules]

    # Create parent pom.xml listing all modules
    modules_xml = "\n".join(f"    <module>{m}</module>" for m in all_modules)
    parent_pom = project_root / "pom.xml"
    parent_pom.write_text(
        f"<project>\n  <modules>\n{modules_xml}\n  </modules>\n</project>\n",
        encoding="utf-8",
    )

    # Create Java source files in ALL modules (both dep and non-dep).
    # Every module gets a file with the same class_name and member_name
    # so we can verify that only dep modules are actually scanned.
    for mod in all_modules:
        if mod == failing_module:
            continue  # failing module is not scanned (it scans its deps)
        src_dir = project_root / mod / "src" / "main" / "java"
        src_dir.mkdir(parents=True, exist_ok=True)
        java_file = src_dir / f"{class_name}.java"
        java_file.write_text(
            f"public class {class_name} {{\n"
            f"    {access} {field_type} {member_name};\n"
            f"}}\n",
            encoding="utf-8",
        )

    # Create the DependencyResolver with project_root pointing to temp dir
    resolver = DependencyResolver(project_root=project_root, group_id="com.test")

    # Pre-populate pom_deps_cache with the generated POM deps
    resolver.state.pom_deps_cache[failing_module] = list(dep_modules)

    # Call extract_type_signature
    result = resolver.extract_type_signature(class_name, member_name, failing_module)

    # ── Assertion 1: Scanned modules are a subset of POM-dep modules ──
    # extract_type_signature iterates dep modules and may return early once a
    # match is found, so not all dep modules are necessarily scanned.  The key
    # invariant is that ONLY dep modules appear in the cache.
    scanned_modules = set(resolver.state.type_sig_cache.keys())
    assert scanned_modules <= set(dep_modules), (
        f"Scanned modules {scanned_modules} are not a subset of dep modules "
        f"{set(dep_modules)}.  Extra: {scanned_modules - set(dep_modules)}"
    )
    # At least one dep module must have been scanned (we have source files)
    assert len(scanned_modules) >= 1, (
        f"No dep modules were scanned at all. dep_modules={dep_modules}"
    )

    # ── Assertion 2: Non-dep modules were NOT scanned ──
    for non_dep_mod in non_dep_modules:
        assert non_dep_mod not in scanned_modules, (
            f"Non-dep module '{non_dep_mod}' was scanned but should NOT have been. "
            f"type_sig_cache keys: {scanned_modules}, dep_modules: {dep_modules}"
        )

    # ── Assertion 3: Correct TypeSignature returned ──
    # The class.member exists in at least one dep module, so result must not be None
    assert result is not None, (
        f"extract_type_signature returned None but '{class_name}.{member_name}' "
        f"exists in dep modules {dep_modules}"
    )
    assert result.class_name == class_name, (
        f"Expected class_name='{class_name}', got '{result.class_name}'"
    )
    assert result.member_name == member_name, (
        f"Expected member_name='{member_name}', got '{result.member_name}'"
    )
    assert result.type_str == field_type, (
        f"Expected type_str='{field_type}', got '{result.type_str}'"
    )
    assert result.module_name in dep_modules, (
        f"Result module_name='{result.module_name}' is not in dep_modules {dep_modules}"
    )
