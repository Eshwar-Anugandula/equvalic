"""
Unit tests for DependencyResolver._get_pom_deps() and ensure_pom_dependency().

Covers:
- _get_pom_deps caching behaviour
- ensure_pom_dependency same-module bypass (Req 1.6)
- ensure_pom_dependency when dep already exists (Req 1.2)
- ensure_pom_dependency when dep is missing and addition succeeds (Req 1.3, 1.4)
- ensure_pom_dependency when dep is missing and addition fails (Req 1.5)
- Cache update after successful addition
- Error handling (never crashes the healing pass)
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.dependency_resolver import DependencyResolver


# ── Helpers ───────────────────────────────────────────────────────────

def _make_resolver(module_names: list[str] | None = None) -> DependencyResolver:
    """Create a DependencyResolver with mocked filesystem."""
    if module_names is None:
        module_names = ["module-a", "module-b", "module-c"]
    with patch(
        "core.dependency_resolver._parse_pom_modules",
        return_value=module_names,
    ), patch.object(Path, "is_file", return_value=True):
        return DependencyResolver(
            project_root=Path("/fake/project"),
            group_id="com.example",
        )


# ── _get_pom_deps tests ──────────────────────────────────────────────

class TestGetPomDeps:
    """Tests for _get_pom_deps caching and parsing."""

    def test_parses_on_first_access(self):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=["module-b", "module-c"],
        ) as mock_parse:
            result = resolver._get_pom_deps("module-a")

        assert result == ["module-b", "module-c"]
        mock_parse.assert_called_once()

    def test_returns_cached_on_second_access(self):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=["module-b"],
        ) as mock_parse:
            first = resolver._get_pom_deps("module-a")
            second = resolver._get_pom_deps("module-a")

        assert first == ["module-b"]
        assert second == ["module-b"]
        # Only parsed once
        mock_parse.assert_called_once()

    def test_caches_empty_list_on_parse_error(self, caplog):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._parse_pom_dependencies",
            side_effect=Exception("XML broken"),
        ):
            with caplog.at_level(logging.WARNING):
                result = resolver._get_pom_deps("module-a")

        assert result == []
        assert "module-a" in resolver.state.pom_deps_cache
        assert "Failed to parse POM deps" in caplog.text

    def test_different_modules_parsed_independently(self):
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._parse_pom_dependencies",
            side_effect=[["module-b"], ["module-a"]],
        ) as mock_parse:
            deps_a = resolver._get_pom_deps("module-a")
            deps_b = resolver._get_pom_deps("module-b")

        assert deps_a == ["module-b"]
        assert deps_b == ["module-a"]
        assert mock_parse.call_count == 2


# ── ensure_pom_dependency tests ───────────────────────────────────────

class TestEnsurePomDependency:
    """Tests for ensure_pom_dependency."""

    def test_same_module_returns_true_immediately(self):
        """Req 1.6: same-module bypass skips POM check entirely."""
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._parse_pom_dependencies",
        ) as mock_parse:
            result = resolver.ensure_pom_dependency("module-a", "module-a")

        assert result is True
        # Should NOT have called _parse_pom_dependencies
        mock_parse.assert_not_called()

    def test_existing_dep_returns_true(self):
        """Req 1.2: dep already declared → return True."""
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=["module-b"],
        ):
            result = resolver.ensure_pom_dependency("module-a", "module-b")

        assert result is True

    def test_missing_dep_added_successfully(self):
        """Req 1.3, 1.4: dep missing → add it → return True."""
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=[],
        ), patch(
            "core.dependency_resolver._add_dependency_to_pom",
            return_value=True,
        ) as mock_add:
            result = resolver.ensure_pom_dependency("module-a", "module-b")

        assert result is True
        mock_add.assert_called_once()

    def test_missing_dep_addition_fails(self, caplog):
        """Req 1.5: dep addition fails → return False, log WARNING."""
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
                result = resolver.ensure_pom_dependency("module-a", "module-b")

        assert result is False
        assert "Failed to add POM dependency" in caplog.text
        assert "module-a" in caplog.text
        assert "module-b" in caplog.text

    def test_cache_updated_after_successful_addition(self):
        """Req 1.7: cache updated so subsequent calls see the new dep."""
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=[],
        ), patch(
            "core.dependency_resolver._add_dependency_to_pom",
            return_value=True,
        ):
            resolver.ensure_pom_dependency("module-a", "module-b")

        # Now module-b should be in the cache for module-a
        assert "module-b" in resolver.state.pom_deps_cache["module-a"]

        # Second call should return True without calling _add_dependency_to_pom again
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._add_dependency_to_pom",
        ) as mock_add:
            result = resolver.ensure_pom_dependency("module-a", "module-b")

        assert result is True
        mock_add.assert_not_called()

    def test_logs_info_on_successful_addition(self, caplog):
        """Req 5.1: INFO log with source module, target module, artifact ID."""
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=[],
        ), patch(
            "core.dependency_resolver._add_dependency_to_pom",
            return_value=True,
        ):
            with caplog.at_level(logging.INFO):
                resolver.ensure_pom_dependency("module-a", "module-b")

        assert "Added POM dependency" in caplog.text
        assert "module-a" in caplog.text
        assert "module-b" in caplog.text

    def test_never_raises_on_unexpected_error(self):
        """The resolver never crashes the healing pass."""
        resolver = _make_resolver()
        with patch(
            "core.dependency_resolver._module_has_source",
            return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            side_effect=RuntimeError("unexpected"),
        ):
            result = resolver.ensure_pom_dependency("module-a", "module-b")

        assert result is False
