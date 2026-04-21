"""
Unit tests for DependencyResolver and PostCompilationHealingModule edge cases.

Covers:
- No parent POM (single-module layout): dependency-aware features disabled (Req 1.8, 4.3)
- Empty package→module map: fallback to _discover_import_in_project (Req 2.6)
- _add_dependency_to_pom failure: import injection skipped, WARNING logged (Req 1.5)
- Missing module source directory: module skipped, DEBUG logged (Req 3.3, 3.7)
- Backward compatibility: no project_root → identical to current behavior (Req 4.3, 4.4, 4.5)
- Lazy initialization: resolver not created at construction time (Req 4.4)
- Resolver init failure: malformed pom.xml → _resolver_init_failed = True (Req 4.5)
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from core.dependency_resolver import DependencyResolver
from core.post_compilation_healing_module import PostCompilationHealingModule


# ── Helpers ───────────────────────────────────────────────────────────


def _make_resolver(module_names: list[str] | None = None) -> DependencyResolver:
    """Create a DependencyResolver with mocked filesystem."""
    if module_names is None:
        module_names = ["module-a", "module-b"]
    with patch(
        "core.dependency_resolver._parse_pom_modules",
        return_value=module_names,
    ), patch.object(Path, "is_file", return_value=True):
        return DependencyResolver(
            project_root=Path("/fake/project"),
            group_id="com.example",
        )


# ── 1. No parent POM ─────────────────────────────────────────────────


class TestNoParentPom:
    """When project_root has no pom.xml, _get_resolver returns None and
    dependency-aware features are disabled (Req 1.8, 4.3)."""

    def test_get_resolver_returns_none_without_pom(self, tmp_path):
        """No pom.xml at project_root → _get_resolver() returns None."""
        module = PostCompilationHealingModule(
            project_root=tmp_path,
            group_id="com.test",
        )
        resolver = module._get_resolver()
        assert resolver is None

    def test_resolver_init_failed_stays_false(self, tmp_path):
        """No pom.xml is not a failure — it's just 'not applicable'.
        _resolver_init_failed should remain False so that if a project_path
        with a pom.xml is later passed, it can still try."""
        module = PostCompilationHealingModule(
            project_root=tmp_path,
            group_id="com.test",
        )
        module._get_resolver()
        assert module._resolver_init_failed is False


# ── 2. Empty package→module map ──────────────────────────────────────


class TestEmptyPackageModuleMap:
    """When _build_package_to_module_map returns {}, resolve_import returns
    None so the caller falls back to _discover_import_in_project (Req 2.6)."""

    def test_resolve_import_returns_none_on_empty_map(self):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._build_package_to_module_map",
            return_value={},
        ):
            result = resolver.resolve_import(
                class_name="SomeClass",
                failing_module="module-a",
                failing_file=Path("/fake/project/module-a/src/main/java/Foo.java"),
            )
        assert result is None


# ── 3. _add_dependency_to_pom failure ────────────────────────────────


class TestAddDependencyFailure:
    """When _add_dependency_to_pom returns False, ensure_pom_dependency
    returns False and a WARNING is logged (Req 1.5)."""

    def test_ensure_pom_dependency_returns_false(self):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=[],
        ), patch(
            "core.dependency_resolver._add_dependency_to_pom",
            return_value=False,
        ):
            result = resolver.ensure_pom_dependency("module-a", "module-b")
        assert result is False

    def test_warning_logged_on_failure(self, caplog):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=[],
        ), patch(
            "core.dependency_resolver._add_dependency_to_pom",
            return_value=False,
        ):
            with caplog.at_level(logging.WARNING):
                resolver.ensure_pom_dependency("module-a", "module-b")
        assert "Failed to add POM dependency" in caplog.text
        assert "module-a" in caplog.text
        assert "module-b" in caplog.text


# ── 4. Missing module source directory ───────────────────────────────


class TestMissingModuleSourceDir:
    """When a module's src/main/java directory doesn't exist,
    _scan_type_signatures returns {} and logs DEBUG (Req 3.3, 3.7)."""

    def test_scan_returns_empty_dict(self, tmp_path):
        """Module dir exists but src/main/java does not."""
        module_dir = tmp_path / "module-x"
        module_dir.mkdir()
        # Do NOT create src/main/java

        resolver = _make_resolver(["module-x"])
        # Override project_root to use tmp_path
        resolver._state.project_root = tmp_path

        result = resolver._scan_type_signatures("module-x")
        assert result == {}

    def test_debug_logged_for_missing_src_dir(self, tmp_path, caplog):
        module_dir = tmp_path / "module-x"
        module_dir.mkdir()

        resolver = _make_resolver(["module-x"])
        resolver._state.project_root = tmp_path

        with caplog.at_level(logging.DEBUG):
            resolver._scan_type_signatures("module-x")
        assert "source directory missing" in caplog.text.lower()


# ── 5. Backward compatibility ────────────────────────────────────────


class TestBackwardCompatibility:
    """PostCompilationHealingModule without project_root behaves identically
    to the pre-feature implementation (Req 4.3, 4.4, 4.5)."""

    def test_no_project_root_resolver_is_none(self):
        module = PostCompilationHealingModule()
        assert module._dependency_resolver is None

    def test_no_project_root_init_failed_is_false(self):
        module = PostCompilationHealingModule()
        assert module._resolver_init_failed is False

    def test_get_resolver_returns_none_without_project_root(self):
        module = PostCompilationHealingModule()
        result = module._get_resolver()
        assert result is None


# ── 6. Lazy initialization ───────────────────────────────────────────


class TestLazyInitialization:
    """Resolver is NOT created at construction time (Req 4.4)."""

    def test_resolver_none_after_construction(self, tmp_path):
        """Even with a valid project_root, the resolver is None right
        after construction — it's only created on first _get_resolver()."""
        # Create a valid parent pom.xml so init *could* succeed
        pom = tmp_path / "pom.xml"
        pom.write_text(
            "<project><modules><module>mod-a</module></modules></project>"
        )
        module = PostCompilationHealingModule(
            project_root=tmp_path,
            group_id="com.test",
        )
        assert module._dependency_resolver is None

    def test_resolver_created_on_first_get_resolver(self, tmp_path):
        """After calling _get_resolver(), the resolver should be created."""
        pom = tmp_path / "pom.xml"
        pom.write_text(
            "<project><modules><module>mod-a</module></modules></project>"
        )
        module = PostCompilationHealingModule(
            project_root=tmp_path,
            group_id="com.test",
        )
        resolver = module._get_resolver()
        assert resolver is not None
        assert module._dependency_resolver is not None


# ── 7. Resolver init failure (malformed POM) ─────────────────────────


class TestResolverInitFailure:
    """Malformed pom.xml → _get_resolver returns None, _resolver_init_failed
    is True, and subsequent calls don't retry (Req 4.5)."""

    def test_malformed_pom_returns_none(self, tmp_path):
        pom = tmp_path / "pom.xml"
        pom.write_text("")  # empty / malformed
        module = PostCompilationHealingModule(
            project_root=tmp_path,
            group_id="com.test",
        )
        resolver = module._get_resolver()
        assert resolver is None

    def test_init_failed_flag_set(self, tmp_path):
        pom = tmp_path / "pom.xml"
        pom.write_text("")
        module = PostCompilationHealingModule(
            project_root=tmp_path,
            group_id="com.test",
        )
        module._get_resolver()
        assert module._resolver_init_failed is True

    def test_does_not_retry_after_failure(self, tmp_path):
        pom = tmp_path / "pom.xml"
        pom.write_text("")
        module = PostCompilationHealingModule(
            project_root=tmp_path,
            group_id="com.test",
        )
        first = module._get_resolver()
        second = module._get_resolver()
        assert first is None
        assert second is None
        assert module._resolver_init_failed is True
