from pathlib import Path

from core.post_compilation_healing_module import PostCompilationHealingModule


def test_heal_primitive_long_to_integer_wraps_setter_expression(tmp_path: Path):
    java_file = tmp_path / "OrdinvService.java"
    java_file.write_text(
        "\n".join(
            [
                "public class OrdinvService {",
                "    void updateInventory(OrdinvProgramContext ctx) {",
                "        ctx.setSqlAvailableQty(availableQty - quantity);",
                "    }",
                "}",
            ]
        ),
        encoding="utf-8",
    )

    healer = PostCompilationHealingModule()
    action = healer._heal_primitive_long_to_integer(java_file, 3)

    updated = java_file.read_text(encoding="utf-8").splitlines()
    assert action is not None and action.success is True
    assert (
        updated[2].strip()
        == "ctx.setSqlAvailableQty(Integer.valueOf((int) (availableQty - quantity)));"
    )


def test_unknown_error_dispatches_lowercase_long_to_integer_message(tmp_path: Path):
    java_file = tmp_path / "OrdinvService.java"
    java_file.write_text(
        "\n".join(
            [
                "public class OrdinvService {",
                "    void updateInventory(OrdinvProgramContext ctx) {",
                "        ctx.setSqlAvailableQty(availableQty - quantity);",
                "    }",
                "}",
            ]
        ),
        encoding="utf-8",
    )

    healer = PostCompilationHealingModule()
    action = healer._heal_unknown_error(
        {
            "line": 3,
            "message": "incompatible types: long cannot be converted to java.lang.Integer",
        },
        java_file,
        tmp_path,
    )

    updated = java_file.read_text(encoding="utf-8").splitlines()
    assert action is not None and action.success is True
    assert "Integer.valueOf((int) (availableQty - quantity))" in updated[2]
