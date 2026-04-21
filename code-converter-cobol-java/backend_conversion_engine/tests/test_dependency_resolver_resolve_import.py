"""
Unit tests for DependencyResolver._get_package_to_module_map() and resolve_import().

Covers:
- _get_package_to_module_map caching behaviour (Req 2.5)
- resolve_import unique match (Req 2.2)
- resolve_import POM-dep preferred (Req 2.3)
- resolve_import priority heuristic tiebreaker (Req 2.4)
- resolve_import no candidates returns None (Req 2.6)
- resolve_import logs resolution path at DEBUG (Req 2.7)
- Priority heuristic ordering: domain > repository > model > other > service
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from core.dependency_resolver import DependencyResolver, ImportResolution


# ── Helpers ───────────────────────────────────────────────────────────

def _make_resolver(module_names: list[str] | None = None) -> DependencyResolver:
    """Create a DependencyResolver with mocked filesystem."""
    if module_names is None:
        module_names = ["module-domain", "module-service", "module-model"]
    with patch(
        "core.dependency_resolver._parse_pom_modules",
        return_value=module_names,
    ), patch.object(Path, "is_file", return_value=True):
        return DependencyResolver(
            project_root=Path("/fake/project"),
            group_id="com.example",
        )


# ── _get_package_to_module_map tests ──────────────────────────────────

class TestGetPackageToModuleMap:
    """Tests for _get_package_to_module_map caching."""

    def test_builds_on_first_access(self):
        resolver = _make_resolver()
        fake_map = {"com.example.domain": "module-domain"}
        with patch(
            "core.dependency_resolver._build_package_to_module_map",
            return_value=fake_map,
        ) as mock_build:
            result = resolver._get_package_to_module_map()

        assert result == fake_map
        mock_build.assert_called_once_with(
            resolver.state.project_root,
            resolver.state.module_names,
        )

    def test_returns_cached_on_second_access(self):
        resolver = _make_resolver()
        fake_map = {"com.example.domain": "module-domain"}
        with patch(
            "core.dependency_resolver._build_package_to_module_map",
            return_value=fake_map,
        ) as mock_build:
            first = resolver._get_package_to_module_map()
            second = resolver._get_package_to_module_map()

        assert first is second
        mock_build.assert_called_once()

    def test_returns_empty_dict_when_no_packages(self):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._build_package_to_module_map",
            return_value={},
        ):
            result = resolver._get_package_to_module_map()

        assert result == {}


# ── resolve_import tests ──────────────────────────────────────────────

class TestResolveImport:
    """Tests for resolve_import resolution logic."""

    def _setup_resolve(
        self,
        resolver: DependencyResolver,
        pkg_map: dict[str, str],
        existing_files: set[str],
        pom_deps: list[str] | None = None,
    ):
        """Return context managers that mock the package map and file checks."""
        if pom_deps is None:
            pom_deps = []

        def fake_is_file(self_path):
            return str(self_path).replace("\\", "/") in existing_files

        return (
            patch(
                "core.dependency_resolver._build_package_to_module_map",
                return_value=pkg_map,
            ),
            patch.object(Path, "is_file", fake_is_file),
            patch(
                "core.dependency_resolver._parse_pom_dependencies",
                return_value=pom_deps,
            ),
        )

    def test_no_candidates_returns_none(self):
        """Req 2.6: no candidates → return None."""
        resolver = _make_resolver()
        pkg_map = {"com.example.domain": "module-domain"}
        # No matching .java file exists
        existing_files: set[str] = set()

        p1, p2, p3 = self._setup_resolve(resolver, pkg_map, existing_files)
        with p1, p2, p3:
            result = resolver.resolve_import("NonExistent", "module-service", Path("/fake/file.java"))

        assert result is None

    def test_unique_match(self):
        """Req 2.2: exactly one candidate → map_unique."""
        resolver = _make_resolver()
        pkg_map = {"com.example.domain": "module-domain"}
        java_path = "/fake/project/module-domain/src/main/java/com/example/domain/Account.java"
        existing_files = {java_path}

        p1, p2, p3 = self._setup_resolve(resolver, pkg_map, existing_files)
        with p1, p2, p3:
            result = resolver.resolve_import("Account", "module-service", Path("/fake/file.java"))

        assert result is not None
        assert result.fqn == "com.example.domain.Account"
        assert result.source_module == "module-domain"
        assert result.resolution_path == "map_unique"
        assert result.pom_dependency_added is False

    def test_pom_dep_preferred(self):
        """Req 2.3: multiple candidates, one is POM dep → map_pom_preferred."""
        modules = ["module-domain", "module-model"]
        resolver = _make_resolver(modules)
        pkg_map = {
            "com.example.domain": "module-domain",
            "com.example.model": "module-model",
        }
        existing_files = {
            "/fake/project/module-domain/src/main/java/com/example/domain/Account.java",
            "/fake/project/module-model/src/main/java/com/example/model/Account.java",
        }
        # module-model is a POM dep of the failing module
        p1, p2, p3 = self._setup_resolve(
            resolver, pkg_map, existing_files, pom_deps=["module-model"]
        )
        with p1, p2, p3:
            result = resolver.resolve_import("Account", "module-service", Path("/fake/file.java"))

        assert result is not None
        assert result.fqn == "com.example.model.Account"
        assert result.source_module == "module-model"
        assert result.resolution_path == "map_pom_preferred"

    def test_priority_heuristic_tiebreaker(self):
        """Req 2.4: multiple POM-dep candidates → priority heuristic."""
        modules = ["module-domain", "module-service"]
        resolver = _make_resolver(modules)
        pkg_map = {
            "com.example.domain": "module-domain",
            "com.example.service": "module-service",
        }
        existing_files = {
            "/fake/project/module-domain/src/main/java/com/example/domain/Account.java",
            "/fake/project/module-service/src/main/java/com/example/service/Account.java",
        }
        # Both are POM deps
        p1, p2, p3 = self._setup_resolve(
            resolver, pkg_map, existing_files,
            pom_deps=["module-domain", "module-service"],
        )
        with p1, p2, p3:
            result = resolver.resolve_import("Account", "module-model", Path("/fake/file.java"))

        assert result is not None
        # domain has higher priority than service
        assert result.fqn == "com.example.domain.Account"
        assert result.source_module == "module-domain"
        assert result.resolution_path == "map_priority"

    def test_priority_heuristic_no_pom_deps(self):
        """When no candidates are POM deps, priority heuristic applies to all."""
        modules = ["module-repository", "module-service"]
        resolver = _make_resolver(modules)
        pkg_map = {
            "com.example.repo": "module-repository",
            "com.example.svc": "module-service",
        }
        existing_files = {
            "/fake/project/module-repository/src/main/java/com/example/repo/Account.java",
            "/fake/project/module-service/src/main/java/com/example/svc/Account.java",
        }
        # No POM deps
        p1, p2, p3 = self._setup_resolve(resolver, pkg_map, existing_files, pom_deps=[])
        with p1, p2, p3:
            result = resolver.resolve_import("Account", "module-other", Path("/fake/file.java"))

        assert result is not None
        # repository has higher priority than service
        assert result.fqn == "com.example.repo.Account"
        assert result.source_module == "module-repository"
        assert result.resolution_path == "map_priority"

    def test_priority_order_domain_gt_repository_gt_model_gt_other_gt_service(self):
        """Verify the full priority ordering."""
        resolver = _make_resolver()
        # domain=0, repository=1, model=2, other=3, service=4
        assert resolver._priority_rank("my-domain-module") == 0
        assert resolver._priority_rank("my-repository-module") == 1
        assert resolver._priority_rank("my-model-module") == 2
        assert resolver._priority_rank("my-other-module") == 3
        assert resolver._priority_rank("my-service-module") == 4

    def test_priority_rank_unknown_keyword_lowest(self):
        """Module with no matching keyword gets lowest priority."""
        resolver = _make_resolver()
        rank = resolver._priority_rank("my-utils-module")
        assert rank == 5  # len(_PRIORITY_KEYWORDS) = 5, lower than service

    def test_priority_tie_prefers_failing_module(self):
        """Equal-priority candidates should prefer the failing module."""
        modules = ["module-util-a", "module-util-b"]
        resolver = _make_resolver(modules)
        pkg_map = {
            "com.example.alpha": "module-util-a",
            "com.example.beta": "module-util-b",
        }
        existing_files = {
            "/fake/project/module-util-a/src/main/java/com/example/alpha/Account.java",
            "/fake/project/module-util-b/src/main/java/com/example/beta/Account.java",
        }

        p1, p2, p3 = self._setup_resolve(
            resolver, pkg_map, existing_files, pom_deps=["module-util-a", "module-util-b"]
        )
        with p1, p2, p3:
            result = resolver.resolve_import("Account", "module-util-b", Path("/fake/file.java"))

        assert result is not None
        assert result.fqn == "com.example.beta.Account"
        assert result.source_module == "module-util-b"
        assert result.resolution_path == "map_priority"

    def test_priority_tie_is_deterministic_by_module_then_package(self):
        """Equal-priority non-caller candidates should resolve deterministically."""
        modules = ["module-util-z", "module-util-a"]
        resolver = _make_resolver(modules)
        pkg_map = {
            "com.example.zeta": "module-util-z",
            "com.example.alpha": "module-util-a",
        }
        existing_files = {
            "/fake/project/module-util-z/src/main/java/com/example/zeta/Account.java",
            "/fake/project/module-util-a/src/main/java/com/example/alpha/Account.java",
        }

        p1, p2, p3 = self._setup_resolve(
            resolver, pkg_map, existing_files, pom_deps=["module-util-z", "module-util-a"]
        )
        with p1, p2, p3:
            result = resolver.resolve_import("Account", "module-caller", Path("/fake/file.java"))

        assert result is not None
        assert result.fqn == "com.example.alpha.Account"
        assert result.source_module == "module-util-a"
        assert result.resolution_path == "map_priority"

    def test_logs_debug_on_resolution(self, caplog):
        """Req 2.7: resolution path logged at DEBUG."""
        resolver = _make_resolver()
        pkg_map = {"com.example.domain": "module-domain"}
        java_path = "/fake/project/module-domain/src/main/java/com/example/domain/Foo.java"
        existing_files = {java_path}

        p1, p2, p3 = self._setup_resolve(resolver, pkg_map, existing_files)
        with p1, p2, p3, caplog.at_level(logging.DEBUG):
            resolver.resolve_import("Foo", "module-service", Path("/fake/file.java"))

        assert "map_unique" in caplog.text
        assert "Foo" in caplog.text

    def test_logs_debug_when_no_candidates(self, caplog):
        """Req 2.7: log when no candidates found."""
        resolver = _make_resolver()
        pkg_map = {"com.example.domain": "module-domain"}
        existing_files: set[str] = set()

        p1, p2, p3 = self._setup_resolve(resolver, pkg_map, existing_files)
        with p1, p2, p3, caplog.at_level(logging.DEBUG):
            resolver.resolve_import("Missing", "module-service", Path("/fake/file.java"))

        assert "no candidates" in caplog.text.lower()
