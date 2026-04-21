"""
Unit tests for DependencyResolver type signature methods:
- _scan_type_signatures()
- _get_type_signatures()
- extract_type_signature()

Covers Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from core.dependency_resolver import DependencyResolver, TypeSignature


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


# ── _scan_type_signatures tests ──────────────────────────────────────


class TestScanTypeSignatures:
    """Tests for _scan_type_signatures parsing Java source files."""

    def test_missing_source_directory_returns_empty(self, caplog):
        """Req 3.7: missing source dir → empty dict, DEBUG log."""
        resolver = _make_resolver()
        with caplog.at_level(logging.DEBUG):
            result = resolver._scan_type_signatures("module-a")

        assert result == {}
        assert "source directory missing" in caplog.text

    def test_empty_source_directory_returns_empty(self, tmp_path, caplog):
        """Req 3.7: empty source dir → empty dict, DEBUG log."""
        # Create the directory structure but no .java files
        src_dir = tmp_path / "module-a" / "src" / "main" / "java"
        src_dir.mkdir(parents=True)

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        with caplog.at_level(logging.DEBUG):
            result = resolver._scan_type_signatures("module-a")

        assert result == {}
        assert "no Java files found" in caplog.text

    def test_parses_field_declarations(self, tmp_path):
        """Req 3.4: extracts field type from 'public BigDecimal accountBalance;'."""
        src_dir = tmp_path / "module-a" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        java_file = src_dir / "Account.java"
        java_file.write_text(
            "package com.example;\n"
            "public class Account {\n"
            "    private BigDecimal accountBalance;\n"
            "    public String accountName;\n"
            "    protected int accountId;\n"
            "}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        result = resolver._scan_type_signatures("module-a")

        assert result["Account.accountBalance"] == "BigDecimal"
        assert result["Account.accountName"] == "String"
        assert result["Account.accountId"] == "int"

    def test_parses_method_return_types(self, tmp_path):
        """Req 3.4: extracts method return type from declarations."""
        src_dir = tmp_path / "module-a" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        java_file = src_dir / "Account.java"
        java_file.write_text(
            "package com.example;\n"
            "public class Account {\n"
            "    public BigDecimal getBalance() { return balance; }\n"
            "    private String getName() { return name; }\n"
            "    protected void setName(String name) { this.name = name; }\n"
            "}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        result = resolver._scan_type_signatures("module-a")

        assert result["Account.getBalance"] == "BigDecimal"
        assert result["Account.getName"] == "String"
        assert result["Account.setName"] == "void"

    def test_parses_generic_types(self, tmp_path):
        """Req 3.4: handles generic types like Optional<Account>."""
        src_dir = tmp_path / "module-a" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        java_file = src_dir / "Service.java"
        java_file.write_text(
            "package com.example;\n"
            "public class Service {\n"
            "    private Optional<Account> account;\n"
            "    public List<String> getNames() { return names; }\n"
            "}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        result = resolver._scan_type_signatures("module-a")

        assert result["Service.account"] == "Optional<Account>"
        assert result["Service.getNames"] == "List<String>"

    def test_scans_multiple_java_files(self, tmp_path):
        """Scans all .java files in the module source tree."""
        src_dir = tmp_path / "module-a" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)

        (src_dir / "Account.java").write_text(
            "public class Account {\n"
            "    public String name;\n"
            "}\n"
        )
        (src_dir / "Transaction.java").write_text(
            "public class Transaction {\n"
            "    private BigDecimal amount;\n"
            "}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        result = resolver._scan_type_signatures("module-a")

        assert result["Account.name"] == "String"
        assert result["Transaction.amount"] == "BigDecimal"

    def test_handles_unreadable_file_gracefully(self, tmp_path, caplog):
        """Unreadable files are skipped with DEBUG log, not crash."""
        src_dir = tmp_path / "module-a" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)

        good_file = src_dir / "Good.java"
        good_file.write_text("public class Good {\n    public int value;\n}\n")

        # Create a file that will fail to read by making it a directory
        # (a trick to cause read_text to fail)
        bad_file = src_dir / "Bad.java"
        bad_file.mkdir()

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        with caplog.at_level(logging.DEBUG):
            result = resolver._scan_type_signatures("module-a")

        # Good file should still be parsed
        assert result["Good.value"] == "int"
        assert "failed to read" in caplog.text


# ── _get_type_signatures tests ───────────────────────────────────────


class TestGetTypeSignatures:
    """Tests for _get_type_signatures caching."""

    def test_caches_on_first_access(self, tmp_path):
        """Req 3.6: scans once, caches result."""
        src_dir = tmp_path / "module-a" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        (src_dir / "Account.java").write_text(
            "public class Account {\n    public String name;\n}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        first = resolver._get_type_signatures("module-a")
        assert first["Account.name"] == "String"

        # Should be cached now
        assert "module-a" in resolver.state.type_sig_cache

    def test_returns_cached_on_second_access(self, tmp_path):
        """Req 3.6: second call returns cached result without re-scanning."""
        src_dir = tmp_path / "module-a" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        (src_dir / "Account.java").write_text(
            "public class Account {\n    public String name;\n}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        first = resolver._get_type_signatures("module-a")
        second = resolver._get_type_signatures("module-a")

        assert first is second  # Same object reference (cached)

    def test_different_modules_cached_independently(self, tmp_path):
        """Each module has its own cache entry."""
        for mod in ["module-a", "module-b"]:
            src_dir = tmp_path / mod / "src" / "main" / "java" / "com" / "example"
            src_dir.mkdir(parents=True)
            (src_dir / "Cls.java").write_text(
                f"public class Cls {{\n    public String val_{mod.replace('-', '_')};\n}}\n"
            )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        sigs_a = resolver._get_type_signatures("module-a")
        sigs_b = resolver._get_type_signatures("module-b")

        assert "Cls.val_module_a" in sigs_a
        assert "Cls.val_module_b" in sigs_b


# ── extract_type_signature tests ─────────────────────────────────────


class TestExtractTypeSignature:
    """Tests for extract_type_signature."""

    def test_finds_field_in_dependent_module(self, tmp_path):
        """Req 3.1, 3.2: finds field type in a POM-dep module."""
        src_dir = tmp_path / "module-b" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        (src_dir / "Account.java").write_text(
            "public class Account {\n"
            "    private BigDecimal accountBalance;\n"
            "}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path

        # Pre-populate POM deps cache: module-a depends on module-b
        resolver._state.pom_deps_cache["module-a"] = ["module-b"]

        result = resolver.extract_type_signature("Account", "accountBalance", "module-a")

        assert result is not None
        assert isinstance(result, TypeSignature)
        assert result.class_name == "Account"
        assert result.member_name == "accountBalance"
        assert result.type_str == "BigDecimal"
        assert result.module_name == "module-b"
        assert result.member_kind == "field"

    def test_finds_method_return_type_in_dependent_module(self, tmp_path):
        """Req 3.1, 3.2: finds method return type in a POM-dep module."""
        src_dir = tmp_path / "module-b" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        (src_dir / "Account.java").write_text(
            "public class Account {\n"
            "    public BigDecimal getBalance() { return balance; }\n"
            "}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path
        resolver._state.pom_deps_cache["module-a"] = ["module-b"]

        result = resolver.extract_type_signature("Account", "getBalance", "module-a")

        assert result is not None
        assert result.type_str == "BigDecimal"
        assert result.member_kind == "method"

    def test_only_scans_pom_dep_modules(self, tmp_path):
        """Req 3.5: only scans declared POM dependencies, not all modules."""
        # module-b has the class (is a POM dep)
        src_b = tmp_path / "module-b" / "src" / "main" / "java" / "com" / "example"
        src_b.mkdir(parents=True)
        (src_b / "Account.java").write_text(
            "public class Account {\n    public String name;\n}\n"
        )

        # module-c also has the class (NOT a POM dep)
        src_c = tmp_path / "module-c" / "src" / "main" / "java" / "com" / "example"
        src_c.mkdir(parents=True)
        (src_c / "Account.java").write_text(
            "public class Account {\n    public int id;\n}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path
        # module-a only depends on module-b, NOT module-c
        resolver._state.pom_deps_cache["module-a"] = ["module-b"]

        result = resolver.extract_type_signature("Account", "name", "module-a")

        assert result is not None
        assert result.type_str == "String"
        assert result.module_name == "module-b"

        # module-c should NOT have been scanned
        assert "module-c" not in resolver.state.type_sig_cache

    def test_returns_none_when_not_found(self, tmp_path):
        """Req 3.3: returns None when no matching declaration found."""
        src_dir = tmp_path / "module-b" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        (src_dir / "Account.java").write_text(
            "public class Account {\n    public String name;\n}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path
        resolver._state.pom_deps_cache["module-a"] = ["module-b"]

        result = resolver.extract_type_signature("Account", "nonExistentField", "module-a")

        assert result is None

    def test_returns_none_when_no_pom_deps(self):
        """Returns None when failing module has no POM dependencies."""
        resolver = _make_resolver()
        resolver._state.pom_deps_cache["module-a"] = []

        result = resolver.extract_type_signature("Account", "name", "module-a")

        assert result is None

    def test_skips_module_with_missing_source_dir(self, tmp_path, caplog):
        """Req 3.7: skips modules with missing source dirs, logs DEBUG."""
        resolver = _make_resolver()
        resolver._state.project_root = tmp_path
        resolver._state.pom_deps_cache["module-a"] = ["module-b"]

        with caplog.at_level(logging.DEBUG):
            result = resolver.extract_type_signature("Account", "name", "module-a")

        assert result is None
        assert "source directory missing" in caplog.text

    def test_logs_debug_when_signature_found(self, tmp_path, caplog):
        """Req 5.5: DEBUG log when type signature extracted."""
        src_dir = tmp_path / "module-b" / "src" / "main" / "java" / "com" / "example"
        src_dir.mkdir(parents=True)
        (src_dir / "Account.java").write_text(
            "public class Account {\n    public BigDecimal balance;\n}\n"
        )

        resolver = _make_resolver()
        resolver._state.project_root = tmp_path
        resolver._state.pom_deps_cache["module-a"] = ["module-b"]

        with caplog.at_level(logging.DEBUG):
            resolver.extract_type_signature("Account", "balance", "module-a")

        assert "extract_type_signature" in caplog.text
        assert "Account" in caplog.text
        assert "balance" in caplog.text
        assert "BigDecimal" in caplog.text

    def test_never_raises_on_error(self):
        """The resolver never crashes the healing pass."""
        resolver = _make_resolver()
        # Force an error by making _get_pom_deps raise
        with patch.object(
            resolver, "_get_pom_deps", side_effect=RuntimeError("unexpected")
        ):
            result = resolver.extract_type_signature("Account", "name", "module-a")

        assert result is None
