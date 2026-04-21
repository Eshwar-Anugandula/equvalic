"""Unit tests for RepositoryGenerator._determine_pk_type composite-PK warning.

Validates: Requirement R1a.5 — _determine_pk_type logs WARNING for composite-PK
entities while continuing to return a scalar type.
"""
import logging
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from generators.repository_generator import RepositoryGenerator


@pytest.fixture
def repo_gen(tmp_path):
    """Create a RepositoryGenerator with mocked dependencies."""
    template_dir = tmp_path / "templates" / "repository"
    template_dir.mkdir(parents=True)
    (template_dir / "repository.java.j2").write_text("")
    fw = MagicMock()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "generators.repository_generator.get_config",
            lambda: MagicMock(),
        )
        gen = RepositoryGenerator(fw, tmp_path / "templates")
    return gen


# --- Composite-PK warning tests ---

def test_composite_pk_logs_warning(repo_gen, caplog):
    """Two or more PK fields → WARNING logged with entity name and field list."""
    domain_class = {
        "name": "OrderLineItem",
        "primary_key_fields": ["orderId", "lineNumber"],
        "fields": [
            {"name": "orderId", "is_primary_key": True, "java_type": "Long"},
            {"name": "lineNumber", "is_primary_key": True, "java_type": "Integer"},
        ],
    }
    with caplog.at_level(logging.WARNING):
        result = repo_gen._determine_pk_type(domain_class)

    # Still returns scalar type from first PK field
    assert result == "Long"
    # Warning must mention entity name and both PK fields
    assert any(
        "OrderLineItem" in r.message
        and "orderId" in r.message
        and "lineNumber" in r.message
        and "v1.4" in r.message
        for r in caplog.records
        if r.levelno == logging.WARNING
    ), f"Expected composite-PK warning, got: {[r.message for r in caplog.records]}"


def test_single_pk_no_composite_warning(repo_gen, caplog):
    """Single PK field → no composite-PK warning."""
    domain_class = {
        "name": "Inventory",
        "primary_key_fields": ["inventoryId"],
        "fields": [
            {"name": "inventoryId", "is_primary_key": True, "java_type": "Long"},
        ],
    }
    with caplog.at_level(logging.WARNING):
        result = repo_gen._determine_pk_type(domain_class)

    assert result == "Long"
    assert not any(
        "composite primary key" in r.message.lower()
        for r in caplog.records
    )


def test_no_pk_fields_attr_no_composite_warning(repo_gen, caplog):
    """Missing primary_key_fields attribute → no composite-PK warning, falls through to default."""
    domain_class = {
        "name": "Legacy",
        "fields": [],
    }
    with caplog.at_level(logging.WARNING):
        result = repo_gen._determine_pk_type(domain_class)

    assert result == "Long"
    assert not any(
        "composite primary key" in r.message.lower()
        for r in caplog.records
    )


def test_empty_pk_fields_no_composite_warning(repo_gen, caplog):
    """Empty primary_key_fields list → no composite-PK warning."""
    domain_class = {
        "name": "NoKey",
        "primary_key_fields": [],
        "fields": [],
    }
    with caplog.at_level(logging.WARNING):
        result = repo_gen._determine_pk_type(domain_class)

    assert result == "Long"
    assert not any(
        "composite primary key" in r.message.lower()
        for r in caplog.records
    )


def test_three_field_composite_pk_logs_warning(repo_gen, caplog):
    """Three PK fields → WARNING logged listing all three."""
    domain_class = {
        "name": "ThreePartKey",
        "primary_key_fields": ["a", "b", "c"],
        "fields": [
            {"name": "a", "is_primary_key": True, "java_type": "int"},
        ],
    }
    with caplog.at_level(logging.WARNING):
        result = repo_gen._determine_pk_type(domain_class)

    # Primitive 'int' wraps to 'Integer'
    assert result == "Integer"
    assert any(
        "a, b, c" in r.message and "v1.4" in r.message
        for r in caplog.records
        if r.levelno == logging.WARNING
    )


def test_scalar_return_preserved_for_composite_pk(repo_gen):
    """Composite PK still returns the scalar type of the first is_primary_key field."""
    domain_class = {
        "name": "CompositePK",
        "primary_key_fields": ["orderId", "lineNumber"],
        "fields": [
            {"name": "orderId", "is_primary_key": True, "java_type": "String"},
            {"name": "lineNumber", "is_primary_key": True, "java_type": "Integer"},
        ],
    }
    result = repo_gen._determine_pk_type(domain_class)
    assert result == "String"
