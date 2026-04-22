from pathlib import Path

from jinja2 import Template


def _render_sql_repository(custom_methods):
    template_path = (
        Path(__file__).resolve().parent.parent
        / "templates"
        / "repository"
        / "sql_repository.java.j2"
    )
    template = Template(template_path.read_text())
    return template.render(
        package="com.example.shared.repository",
        entity_package="com.example.shared.model",
        entity_class="Inventory",
        repository_class="InventoryRepository",
        custom_methods=custom_methods,
        pk_type="Long",
    )


def test_sql_repository_template_imports_optional_for_optional_methods():
    rendered = _render_sql_repository(
        [
            {
                "name": "findByProductId",
                "return_type": "Optional<Inventory>",
                "parameters": [{"name": "productId", "type": "String"}],
            }
        ]
    )

    assert "import java.util.Optional;" in rendered
    assert "Optional<Inventory> findByProductId(String productId);" in rendered


def test_sql_repository_template_omits_optional_import_when_unused():
    rendered = _render_sql_repository(
        [
            {
                "name": "findAllByStatus",
                "return_type": "List<Inventory>",
                "parameters": [{"name": "status", "type": "String"}],
            }
        ]
    )

    assert "import java.util.Optional;" not in rendered
    assert "import java.util.List;" in rendered
