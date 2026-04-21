"""Unit tests for RepositoryGenerator._generate_repository SQL-derived method inclusion.

Validates: Requirements R1.7, R1.9 — SQL-derived methods are included in the
repository interface template context, with @Lock annotation for locked methods.
"""
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from generators.repository_generator import RepositoryGenerator


@pytest.fixture
def template_dir(tmp_path):
    """Set up a template directory with the real repository template."""
    repo_tpl_dir = tmp_path / "templates" / "repository"
    repo_tpl_dir.mkdir(parents=True)
    # Copy the real template
    real_template = (
        Path(__file__).resolve().parent.parent
        / "templates" / "repository" / "repository.java.j2"
    )
    repo_tpl_dir_file = repo_tpl_dir / "repository.java.j2"
    repo_tpl_dir_file.write_text(real_template.read_text())
    return tmp_path / "templates"


@pytest.fixture
def repo_gen(template_dir):
    """Create a RepositoryGenerator with mocked dependencies."""
    fw = MagicMock()
    mock_config = MagicMock()
    mock_config.base_package = "com.example"
    mock_config.entity_package = "com.example.entity"
    mock_config.repository_package = "com.example.repository"
    mock_config.shared_module = "shared"
    mock_config.is_searchable_field.return_value = False
    mock_config.searchable_patterns = []
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "generators.repository_generator.get_config",
            lambda: mock_config,
        )
        gen = RepositoryGenerator(fw, template_dir)
    return gen


def _make_domain_class(name="Inventory", pk_fields=None):
    """Helper to build a minimal domain class dict."""
    return {
        "name": name,
        "primary_key_fields": pk_fields or ["inventoryId"],
        "fields": [
            {"name": "inventoryId", "is_primary_key": True, "java_type": "Long"},
        ],
        "cobol_record_name": name.upper(),
    }


def _make_manifest():
    return {"project_metadata": {"base_package": "com.example"}}


def _make_method(entity_name, method_name, return_type="Optional<Inventory>",
                 parameters=None, is_locked=False):
    """Helper to build a SQL-derived method dict."""
    return {
        "entity_name": entity_name,
        "method_name": method_name,
        "return_type": return_type,
        "parameters": parameters or [{"name": "inventoryId", "type": "Long"}],
        "is_locked": is_locked,
        "update_classification": None,
        "sql_type": "SELECT",
        "original_sql": "SELECT * FROM INVENTORY WHERE INVENTORY_ID = ?",
    }


# --- SQL-derived methods filtering ---

def test_sql_derived_methods_filtered_to_entity(repo_gen, tmp_path):
    """Only methods matching the current entity_name are included in context."""
    from jinja2 import Template

    domain_class = _make_domain_class("Inventory")
    manifest = _make_manifest()

    methods = [
        _make_method("Inventory", "findByInventoryId"),
        _make_method("Order", "findByOrderId",
                     return_type="Optional<Order>",
                     parameters=[{"name": "orderId", "type": "Long"}]),
    ]

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    result = repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=methods,
    )

    # Verify the written content includes Inventory method but not Order method
    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "findByInventoryId" in written_content
    assert "findByOrderId" not in written_content


def test_no_sql_derived_methods_passed(repo_gen, tmp_path):
    """When sql_derived_methods is None, no SQL-derived section appears."""
    from jinja2 import Template

    domain_class = _make_domain_class("Inventory")
    manifest = _make_manifest()

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=None,
    )

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "SQL-derived" not in written_content


def test_empty_sql_derived_methods_list(repo_gen, tmp_path):
    """When sql_derived_methods is an empty list, no SQL-derived section appears."""
    from jinja2 import Template

    domain_class = _make_domain_class("Inventory")
    manifest = _make_manifest()

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=[],
    )

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "SQL-derived" not in written_content


# --- @Lock annotation ---

def test_locked_method_gets_lock_annotation(repo_gen, tmp_path):
    """Methods with is_locked: True get @Lock(LockModeType.PESSIMISTIC_WRITE)."""
    from jinja2 import Template

    domain_class = _make_domain_class("Inventory")
    manifest = _make_manifest()

    methods = [
        _make_method("Inventory", "findByInventoryId", is_locked=True),
    ]

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=methods,
    )

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "@Lock(LockModeType.PESSIMISTIC_WRITE)" in written_content
    assert "import org.springframework.data.jpa.repository.Lock;" in written_content
    assert "import jakarta.persistence.LockModeType;" in written_content


def test_unlocked_method_no_lock_annotation(repo_gen, tmp_path):
    """Methods with is_locked: False do not get @Lock annotation."""
    from jinja2 import Template

    domain_class = _make_domain_class("Inventory")
    manifest = _make_manifest()

    methods = [
        _make_method("Inventory", "findByInventoryId", is_locked=False),
    ]

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=methods,
    )

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "@Lock" not in written_content
    assert "LockModeType" not in written_content


def test_mixed_locked_and_unlocked_methods(repo_gen, tmp_path):
    """Lock imports present when at least one method is locked."""
    from jinja2 import Template

    domain_class = _make_domain_class("Inventory")
    manifest = _make_manifest()

    methods = [
        _make_method("Inventory", "findByInventoryId", is_locked=False),
        _make_method("Inventory", "findByInventoryIdForUpdate", is_locked=True),
    ]

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=methods,
    )

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    # Lock imports present because at least one method is locked
    assert "import org.springframework.data.jpa.repository.Lock;" in written_content
    assert "import jakarta.persistence.LockModeType;" in written_content
    # Only the locked method gets the annotation
    assert written_content.count("@Lock(LockModeType.PESSIMISTIC_WRITE)") == 1


# --- Method signature rendering ---

def test_method_parameters_rendered(repo_gen, tmp_path):
    """Method parameters are rendered with correct types and names."""
    from jinja2 import Template

    domain_class = _make_domain_class("OrderLineItem", pk_fields=["orderId", "lineNumber"])
    domain_class["fields"] = [
        {"name": "orderId", "is_primary_key": True, "java_type": "Long"},
        {"name": "lineNumber", "is_primary_key": True, "java_type": "Integer"},
    ]
    manifest = _make_manifest()

    methods = [
        _make_method(
            "OrderLineItem",
            "findByOrderIdAndLineNumber",
            return_type="Optional<OrderLineItem>",
            parameters=[
                {"name": "orderId", "type": "Long"},
                {"name": "lineNumber", "type": "Integer"},
            ],
        ),
    ]

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=methods,
    )

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "Optional<OrderLineItem> findByOrderIdAndLineNumber(Long orderId, Integer lineNumber);" in written_content


def test_delete_method_rendered(repo_gen, tmp_path):
    """deleteBy methods are rendered correctly."""
    from jinja2 import Template

    domain_class = _make_domain_class("Inventory")
    manifest = _make_manifest()

    methods = [
        _make_method(
            "Inventory",
            "deleteByInventoryId",
            return_type="void",
            parameters=[{"name": "inventoryId", "type": "Long"}],
        ),
    ]

    tpl_text = repo_gen.template_path.read_text()
    template = Template(tpl_text)

    repo_gen._generate_repository(
        domain_class, template, tmp_path, manifest,
        sql_derived_methods=methods,
    )

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "void deleteByInventoryId(Long inventoryId);" in written_content


# --- generate() pass-through ---

def test_generate_passes_sql_derived_methods(repo_gen, tmp_path):
    """The generate() method passes sql_derived_methods through to _generate_repository."""
    domain_class = _make_domain_class("Inventory")
    manifest = {
        "enriched_manifest": {"domain_classes": [domain_class]},
        "project_metadata": {"base_package": "com.example"},
    }

    methods = [
        _make_method("Inventory", "findByInventoryId"),
    ]

    repo_gen.generate(manifest, tmp_path, sql_derived_methods=methods)

    written_content = repo_gen.file_writer.write_java_class.call_args[0][2]
    assert "findByInventoryId" in written_content


def test_generate_without_sql_derived_methods(repo_gen, tmp_path):
    """The generate() method works without sql_derived_methods (backward compat)."""
    domain_class = _make_domain_class("Inventory")
    manifest = {
        "enriched_manifest": {"domain_classes": [domain_class]},
        "project_metadata": {"base_package": "com.example"},
    }

    # Call without sql_derived_methods — should not raise
    result = repo_gen.generate(manifest, tmp_path)
    assert isinstance(result, list)
