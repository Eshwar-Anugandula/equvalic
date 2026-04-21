"""
Unit tests for EntityGenerator._determine_primary_keys composite PK detection.

Validates: Requirements R1a.1, R1a.2
"""
import logging
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def entity_generator():
    """Create an EntityGenerator with a mocked config_loader."""
    with patch("generators.entity_generator.get_config") as mock_get_config:
        mock_config_loader = MagicMock()
        mock_config_loader.entity_package = "com.example.entity"
        mock_config_loader.is_primary_key_field.return_value = False
        mock_get_config.return_value = mock_config_loader

        from generators.entity_generator import EntityGenerator

        gen = EntityGenerator(
            template_renderer=MagicMock(),
            config={"generation": {"use_lombok": True}},
        )
        # Expose the mock so tests can configure pattern matching
        gen._mock_config_loader = mock_config_loader
        yield gen


# ── Detection priority (a): explicit is_primary_key: True ──────────────


class TestExplicitPrimaryKey:
    def test_single_explicit_pk(self, entity_generator):
        fields = [
            {"name": "orderId", "type": "Long", "is_primary_key": True},
            {"name": "status", "type": "String"},
        ]
        pks = entity_generator._determine_primary_keys(fields)
        assert pks == [fields[0]]

    def test_multiple_explicit_pks_returns_all(self, entity_generator):
        """Composite PK via explicit metadata returns all marked fields."""
        fields = [
            {"name": "orderId", "type": "Long", "is_primary_key": True},
            {"name": "lineNumber", "type": "Integer", "is_primary_key": True},
            {"name": "status", "type": "String"},
        ]
        pks = entity_generator._determine_primary_keys(fields)
        assert len(pks) == 2
        assert pks[0]["name"] == "orderId"
        assert pks[1]["name"] == "lineNumber"

    def test_explicit_pk_takes_priority_over_pattern(self, entity_generator):
        """Explicit is_primary_key wins even if pattern would also match."""
        entity_generator._mock_config_loader.is_primary_key_field.return_value = True
        fields = [
            {"name": "orderId", "type": "Long", "is_primary_key": True},
            {"name": "customerId", "type": "Long"},
        ]
        pks = entity_generator._determine_primary_keys(fields)
        # Only the explicitly marked field, not the pattern-matched one
        assert len(pks) == 1
        assert pks[0]["name"] == "orderId"

    def test_explicit_false_not_treated_as_pk(self, entity_generator):
        """is_primary_key: False should not be selected."""
        fields = [
            {"name": "orderId", "type": "Long", "is_primary_key": False},
            {"name": "status", "type": "String"},
        ]
        # No explicit PKs, no pattern match → fallback
        pks = entity_generator._determine_primary_keys(fields)
        assert len(pks) == 1
        assert pks[0]["name"] == "orderId"  # fallback to first


# ── Detection priority (b): config_loader pattern match ────────────────


class TestPatternMatchedPrimaryKey:
    def test_single_pattern_match(self, entity_generator):
        entity_generator._mock_config_loader.is_primary_key_field.side_effect = (
            lambda name: name == "orderId"
        )
        fields = [
            {"name": "orderId", "type": "Long"},
            {"name": "status", "type": "String"},
        ]
        pks = entity_generator._determine_primary_keys(fields)
        assert len(pks) == 1
        assert pks[0]["name"] == "orderId"

    def test_multiple_pattern_matches(self, entity_generator):
        """Multiple fields matching the PK pattern → composite PK."""
        entity_generator._mock_config_loader.is_primary_key_field.side_effect = (
            lambda name: name in ("orderId", "lineNumber")
        )
        fields = [
            {"name": "orderId", "type": "Long"},
            {"name": "lineNumber", "type": "Integer"},
            {"name": "status", "type": "String"},
        ]
        pks = entity_generator._determine_primary_keys(fields)
        assert len(pks) == 2
        assert [p["name"] for p in pks] == ["orderId", "lineNumber"]


# ── Detection priority (c): fallback to first field with WARNING ───────


class TestFallbackPrimaryKey:
    def test_fallback_returns_first_field(self, entity_generator):
        fields = [
            {"name": "status", "type": "String"},
            {"name": "amount", "type": "BigDecimal"},
        ]
        pks = entity_generator._determine_primary_keys(fields)
        assert len(pks) == 1
        assert pks[0]["name"] == "status"

    def test_fallback_logs_warning(self, entity_generator, caplog):
        fields = [{"name": "status", "type": "String"}]
        with caplog.at_level(logging.WARNING, logger="generators.entity_generator"):
            entity_generator._determine_primary_keys(fields)
        assert any("No primary key detected" in r.message for r in caplog.records)
        assert any("status" in r.message for r in caplog.records)


# ── Empty fields → empty list ──────────────────────────────────────────


class TestEmptyFields:
    def test_empty_list_returns_empty(self, entity_generator):
        assert entity_generator._determine_primary_keys([]) == []


# ── Thin wrapper _determine_primary_key ────────────────────────────────


class TestDeterminePrimaryKeyWrapper:
    def test_returns_first_pk(self, entity_generator):
        fields = [
            {"name": "orderId", "type": "Long", "is_primary_key": True},
            {"name": "lineNumber", "type": "Integer", "is_primary_key": True},
        ]
        pk = entity_generator._determine_primary_key(fields)
        assert pk["name"] == "orderId"

    def test_returns_none_for_empty(self, entity_generator):
        assert entity_generator._determine_primary_key([]) is None
