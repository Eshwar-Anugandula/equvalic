from pathlib import Path

from core.post_compilation_healing_module import PostCompilationHealingModule


def test_heal_unreachable_statement_comments_orphan_block_brace(tmp_path: Path):
    java_file = tmp_path / "OrdvalService.java"
    java_file.write_text(
        "\n".join(
            [
                "public class OrdvalService {",
                "    public void validateCustomer() {",
                "        // IF SQLCODE = 0",
                "        if (ctx.getSqlCode() == null || ctx.getSqlCode() == 0) {",
                "            // No further statements provided by IR for this IF block.",
                "        }",
                "    }",
                "    public void writeValidOrder() {}",
                "}",
            ]
        ),
        encoding="utf-8",
    )

    healer = PostCompilationHealingModule()
    action = healer._heal_unreachable_statement({"line": 4}, java_file)

    updated = java_file.read_text(encoding="utf-8").splitlines()
    assert action is not None and action.success is True
    assert updated[3].strip().startswith("// Gate D: removed unreachable statement:")
    assert updated[5].strip() == "// Gate D: removed orphan closing brace after unreachable block"
    assert updated[6].strip() == "}"
