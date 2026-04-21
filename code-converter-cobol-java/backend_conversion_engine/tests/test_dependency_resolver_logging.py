"""
Unit tests for DependencyResolver logging verification.

Verifies that INFO / WARNING / DEBUG log messages contain the required fields
per Requirement 5 of the dependency-aware-healing spec.

- Req 5.1: INFO on POM dependency added (source module, target module, artifact ID)
- Req 5.2: WARNING on failed POM dependency addition (failing module, target module)
- Req 5.3: INFO on ambiguous class resolution (all candidates, chosen resolution)
- Req 5.4: DEBUG on fallback scan (class name)
- Req 5.5: DEBUG on type signature extracted (class name, member name, inferred type)
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from core.dependency_resolver import DependencyResolver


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


# ── Req 5.1: INFO on POM dependency added ────────────────────────────


class TestInfoOnPomDependencyAdded:
    """When ensure_pom_dependency adds a new dependency, an INFO log must
    contain the source module, target module, and artifact ID."""

    def test_info_log_contains_required_fields(self, caplog):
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
            with caplog.at_level(logging.INFO, logger="core.dependency_resolver"):
                result = resolver.ensure_pom_dependency("module-a", "module-b")

        assert result is True

        info_messages = [
            r.message for r in caplog.records if r.levelno == logging.INFO
        ]
        assert len(info_messages) >= 1, "Expected at least one INFO log message"

        msg = info_messages[0]
        # Source module name
        assert "module-a" in msg, f"Source module 'module-a' not found in: {msg}"
        # Target module name / artifact ID
        assert "module-b" in msg, f"Target module 'module-b' not found in: {msg}"


# ── Req 5.2: WARNING on failed POM dependency addition ───────────────


class TestWarningOnFailedPomAddition:
    """When _add_dependency_to_pom returns False, a WARNING log must
    contain the failing module and target module."""

    def test_warning_log_contains_required_fields(self, caplog):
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
            with caplog.at_level(logging.WARNING, logger="core.dependency_resolver"):
                result = resolver.ensure_pom_dependency("module-a", "module-b")

        assert result is False

        warning_messages = [
            r.message for r in caplog.records if r.levelno == logging.WARNING
        ]
        assert len(warning_messages) >= 1, "Expected at least one WARNING log message"

        msg = warning_messages[0]
        # Failing module name
        assert "module-a" in msg, f"Failing module 'module-a' not found in: {msg}"
        # Target module name
        assert "module-b" in msg, f"Target module 'module-b' not found in: {msg}"


# ── Req 5.3: INFO on ambiguous class resolution ──────────────────────


class TestInfoOnAmbiguousClassResolution:
    """When resolve_import encounters multiple candidates, an INFO log must
    list all candidate modules and the chosen resolution."""

    def test_info_log_contains_candidates_and_chosen(self, caplog):
        resolver = _make_resolver(["mod-domain", "mod-service"])

        # Two packages map to two different modules
        pkg_map = {
            "com.example.domain": "mod-domain",
            "com.example.service": "mod-service",
        }

        with patch(
            "core.dependency_resolver._build_package_to_module_map",
            return_value=pkg_map,
        ), patch.object(
            Path, "is_file", return_value=True,
        ), patch(
            "core.dependency_resolver._parse_pom_dependencies",
            return_value=["mod-domain", "mod-service"],
        ):
            with caplog.at_level(logging.INFO, logger="core.dependency_resolver"):
                result = resolver.resolve_import(
                    class_name="Account",
                    failing_module="mod-service",
                    failing_file=Path("/fake/project/mod-service/src/main/java/Foo.java"),
                )

        assert result is not None

        info_messages = [
            r.message for r in caplog.records if r.levelno == logging.INFO
        ]
        assert len(info_messages) >= 1, "Expected at least one INFO log for ambiguous resolution"

        msg = info_messages[0]
        # All candidate modules should appear
        assert "mod-domain" in msg, f"Candidate 'mod-domain' not found in: {msg}"
        assert "mod-service" in msg, f"Candidate 'mod-service' not found in: {msg}"
        # Chosen resolution should appear
        assert result.fqn in msg or result.source_module in msg, (
            f"Chosen resolution not found in: {msg}"
        )


# ── Req 5.4: DEBUG on fallback scan ──────────────────────────────────


class TestDebugOnFallbackScan:
    """When resolve_import finds no candidates, a DEBUG log must contain
    the class name."""

    def test_debug_log_contains_class_name(self, caplog):
        resolver = _make_resolver()

        # Empty package map → no candidates → returns None
        with patch(
            "core.dependency_resolver._build_package_to_module_map",
            return_value={},
        ):
            with caplog.at_level(logging.DEBUG, logger="core.dependency_resolver"):
                result = resolver.resolve_import(
                    class_name="MissingClass",
                    failing_module="module-a",
                    failing_file=Path("/fake/project/module-a/src/main/java/Foo.java"),
                )

        assert result is None

        debug_messages = [
            r.message for r in caplog.records if r.levelno == logging.DEBUG
        ]
        assert len(debug_messages) >= 1, "Expected at least one DEBUG log message"

        # At least one DEBUG message should mention the class name
        assert any("MissingClass" in m for m in debug_messages), (
            f"Class name 'MissingClass' not found in any DEBUG message: {debug_messages}"
        )


# ── Req 5.5: DEBUG on type signature extracted ───────────────────────


class TestDebugOnTypeSignatureExtracted:
    """When extract_type_signature finds a match, a DEBUG log must contain
    the class name, member name, and inferred type."""

    def test_debug_log_contains_required_fields(self, tmp_path, caplog):
        # Set up a module with a Java file containing a field declaration
        mod_dir = tmp_path / "mod-dep" / "src" / "main" / "java" / "com" / "example"
        mod_dir.mkdir(parents=True)
        java_file = mod_dir / "Account.java"
        java_file.write_text(
            "package com.example;\n"
            "public class Account {\n"
            "    private BigDecimal accountBalance;\n"
            "}\n"
        )

        resolver = _make_resolver(["mod-caller", "mod-dep"])
        resolver._state.project_root = tmp_path

        # Pre-populate pom_deps_cache so extract_type_signature scans mod-dep
        resolver._state.pom_deps_cache["mod-caller"] = ["mod-dep"]

        with caplog.at_level(logging.DEBUG, logger="core.dependency_resolver"):
            result = resolver.extract_type_signature(
                class_name="Account",
                member_name="accountBalance",
                failing_module="mod-caller",
            )

        assert result is not None
        assert result.type_str == "BigDecimal"

        debug_messages = [
            r.message for r in caplog.records if r.levelno == logging.DEBUG
        ]
        assert len(debug_messages) >= 1, "Expected at least one DEBUG log message"

        # Find the message about the extracted type signature
        sig_messages = [
            m for m in debug_messages
            if "Account" in m and "accountBalance" in m
        ]
        assert len(sig_messages) >= 1, (
            f"No DEBUG message with class and member name found in: {debug_messages}"
        )

        msg = sig_messages[0]
        assert "Account" in msg, f"Class name 'Account' not found in: {msg}"
        assert "accountBalance" in msg, f"Member name 'accountBalance' not found in: {msg}"
        assert "BigDecimal" in msg, f"Inferred type 'BigDecimal' not found in: {msg}"
