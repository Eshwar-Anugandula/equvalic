"""Tests for Stage 6.9 duplicate_logic_agent."""

import json
import tempfile
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _ir(program_name: str, para_name: str, statements: list):
    return {
        "program_name": program_name,
        "procedure_division": {
            "paragraphs": [
                {"name": para_name, "statements": statements},
            ]
        },
    }


SHARED_STMTS = [
    {"type": "MOVE", "from": "A", "to": "B"},
    {"type": "COMPUTE", "expr": "X = Y + 1"},
]


def test_aggregate_finds_cross_program_duplicate():
    from modules.batch.services.duplicate_logic_agent import (
        aggregate_duplicate_logic,
        build_candidates_document,
    )

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for prog, stem in [("PROGA", "batch_PROGA"), ("PROGB", "batch_PROGB")]:
            d = root / "analysis" / "analysis" / stem / "ir"
            d.mkdir(parents=True)
            with open(d / "IR.json", "w", encoding="utf-8") as f:
                json.dump(_ir(prog, "P1", SHARED_STMTS), f)

        irs = sorted((root / "analysis" / "analysis").glob("batch_*/ir/IR.json"))
        buckets, _ = aggregate_duplicate_logic(irs, project_root=root)
        assert buckets
        doc = build_candidates_document(buckets, min_programs=2)
        assert doc["candidates"]
        assert doc["candidates"][0]["program_count"] >= 2


def test_generate_writes_file():
    from modules.batch.services.duplicate_logic_agent import generate_shared_util_candidates

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for stem in ["batch_A", "batch_B"]:
            d = root / "analysis" / "analysis" / stem / "ir"
            d.mkdir(parents=True)
            with open(d / "IR.json", "w", encoding="utf-8") as f:
                json.dump(_ir(stem.replace("batch_", ""), "X", SHARED_STMTS), f)

        r = generate_shared_util_candidates(root, "t")
        assert r["success"]
        p = Path(r["path"])
        assert p.exists()
        data = json.loads(p.read_text(encoding="utf-8"))
        assert data["meta"]["stage"] == "6.9"
        assert r.get("candidates", 0) >= 1
