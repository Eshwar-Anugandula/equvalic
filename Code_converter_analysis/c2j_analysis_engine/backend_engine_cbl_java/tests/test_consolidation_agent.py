"""Tests for Stage 6.8 consolidation_agent."""

import json
import tempfile
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _ir_with_x1_flag(program_name: str):
    return {
        "program_name": program_name,
        "data_model": {
            "records": [
                {
                    "name": "WS",
                    "fields": [
                        {
                            "name": "F1",
                            "pic": "X(1)",
                            "condition_values": ["Y", "N"],
                        },
                        {
                            "name": "F2",
                            "pic": "X(1)",
                            "condition_values": ["A", "B"],
                        },
                    ],
                }
            ]
        },
    }


def test_build_consolidation_document_emits_patterns():
    from modules.batch.services.consolidation_agent import build_consolidation_document

    stats = {
        "X(1)": {
            "program_count": 5,
            "field_occurrences": 20,
            "with_88_semantics": 10,
            "ratio_88": 0.5,
            "sample_programs": ["A", "B", "C", "D", "E"],
        }
    }
    doc = build_consolidation_document(stats, min_programs=3, min_fields=8)
    assert doc["semantic_tag_overrides"]
    assert any(p.get("kind") == "pic_boolean_signal" for p in doc["emergent_patterns"])


def test_generate_consolidation_rules_writes_file():
    from modules.batch.services.consolidation_agent import generate_consolidation_rules

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        analysis = root / "analysis" / "analysis"
        for i in range(4):
            b = analysis / f"batch_P{i}"
            irp = b / "ir"
            irp.mkdir(parents=True)
            with open(irp / "IR.json", "w", encoding="utf-8") as f:
                json.dump(_ir_with_x1_flag(f"P{i}"), f)

        result = generate_consolidation_rules(root, "testproj")
        assert result["success"]
        out = Path(result["path"])
        assert out.exists()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["meta"]["stage"] == "6.8"
        assert data["meta"].get("ir_files_scanned") == 4
        assert result.get("patterns", 0) >= 1
        assert result.get("overrides", 0) >= 1
