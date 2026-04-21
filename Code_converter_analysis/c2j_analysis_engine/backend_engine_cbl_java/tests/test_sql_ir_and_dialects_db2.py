"""
Phase 0.2: Tests for SqlIR and metadata.dialects.db2 after IR enrichment.

Ensures that after enrich_ir_with_sql(), IR contains:
- metadata.dialects.db2 with statements, cursors, transactions, all_host_variables
- Optional reconciliation when extractor and SQLGlot both present
"""
import json
import tempfile
from pathlib import Path

import pytest


def test_sql_ir_builder_produces_dialects_db2_structure():
    """SqlIR serialization has expected top-level keys for metadata.dialects.db2."""
    from core.sql_ir_builder import build_sql_ir_from_extractor_output, sql_ir_to_dict
    from core.sql_extractor import SQLStatement

    stmt = SQLStatement(
        line_number=1,
        sql_type="SELECT",
        original_sql="SELECT A, B FROM T1 WHERE :X = 1",
        host_variables=["X"],
        tables=["T1"],
        columns=["A", "B"],
        indicator_variables=None,
    )
    sql_statements = {1: stmt}
    sql_ir = build_sql_ir_from_extractor_output(sql_statements, use_sqlglot=False)
    d = sql_ir_to_dict(sql_ir)
    assert "statements" in d
    assert "cursors" in d
    assert "transactions" in d
    assert "all_host_variables" in d
    assert "metadata" in d
    assert len(d["statements"]) == 1
    assert d["statements"][0]["sql_type"] == "SELECT"
    assert len(d["all_host_variables"]) == 1
    assert d["all_host_variables"][0]["cobol_name"] == "X"


def test_ir_enricher_adds_dialects_db2(tmp_path):
    """After enrich_ir_with_sql, IR file contains metadata.dialects.db2."""
    from core.ir_enricher import IREnricher
    from core.sql_extractor import SQLExtractor

    # Minimal IR
    ir_data = {
        "program_name": "TESTPGM",
        "data_model": {"records": []},
        "io": {"files": []},
        "control_flow": {"entry_point": "MAIN", "paragraphs": []},
        "metadata": {},
    }
    ir_path = tmp_path / "IR.json"
    ir_path.write_text(json.dumps(ir_data, indent=2))

    # Preprocessed file with one SQL statement (preprocessor outputs *> [SQL] ... and placeholder)
    preprocessed = tmp_path / "TESTPGM_preprocessed.cbl"
    preprocessed.write_text("""
       IDENTIFICATION DIVISION.
       PROGRAM-ID. TESTPGM.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 T1.
       PROCEDURE DIVISION.
       MAIN.
      *> [SQL] EXEC SQL SELECT A FROM T1 END-EXEC.
           CONTINUE.
           GOBACK.
    """)

    enricher = IREnricher()
    result = enricher.enrich_ir_with_sql(ir_path, preprocessed, output_path=ir_path)
    assert result is not None
    assert "metadata" in result
    assert "dialects" in result["metadata"]
    assert "db2" in result["metadata"]["dialects"]
    db2 = result["metadata"]["dialects"]["db2"]
    assert "statements" in db2
    assert len(db2["statements"]) >= 1
    assert "all_host_variables" in db2
