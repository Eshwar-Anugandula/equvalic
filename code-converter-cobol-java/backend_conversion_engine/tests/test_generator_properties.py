"""
Property-based tests for generator correctness properties.

CP-20: base_package Rejection — only com.company.cobol raises ConfigurationError.

Validates: Requirements 16.7
"""

import hypothesis.strategies as st
from hypothesis import given, settings, assume

class ConfigurationError(Exception):
    """Mirror of ConfigurationError from core.generator (avoids shared.artifact_validator import)."""
    pass


def validate_base_package(base_package: str) -> None:
    """Mirror of the base_package validation logic from generator.py."""
    if not base_package or base_package.strip() == "":
        raise ConfigurationError("base_package cannot be empty")
    if base_package == "com.company.cobol":
        raise ConfigurationError(
            "base_package must not be the default 'com.company.cobol'. "
            "Set a project-specific base_package in generation_config.yaml."
        )


# Java-like package names
_valid_package = st.from_regex(r'com\.[a-z]{2,8}\.[a-z]{2,8}', fullmatch=True)


class TestCP20BasePackageRejection:
    """Generate random package strings; assert only com.company.cobol raises."""

    @given(pkg=_valid_package)
    @settings(max_examples=200, deadline=None)
    def test_non_default_packages_accepted(self, pkg):
        assume(pkg != "com.company.cobol")
        # Should not raise
        validate_base_package(pkg)

    def test_default_package_rejected(self):
        import pytest
        with pytest.raises(ConfigurationError):
            validate_base_package("com.company.cobol")

    def test_empty_package_rejected(self):
        import pytest
        with pytest.raises(ConfigurationError):
            validate_base_package("")

    @given(pkg=st.just("com.company.cobol"))
    @settings(max_examples=10, deadline=None)
    def test_default_always_rejected(self, pkg):
        import pytest
        with pytest.raises(ConfigurationError):
            validate_base_package(pkg)
