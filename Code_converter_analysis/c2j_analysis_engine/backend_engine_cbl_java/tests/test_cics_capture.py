"""
Phase E: Tests for CICS capture (extractor Phase A, enricher Phase B).
"""
import json
import tempfile
from pathlib import Path

import pytest


# ---- Extractor: CICS verb recognition (Phase A) ----
def test_cics_extractor_return():
    from core.sql_extractor import SQLExtractor
    e = SQLExtractor()
    stmt = e._parse_sql_statement("EXEC CICS RETURN END-EXEC", 1, "CICS")
    assert stmt is not None
    assert stmt.sql_type == "CICS_RETURN"
    assert stmt.tables == []
    assert stmt.host_variables == []


def test_cics_extractor_link():
    from core.sql_extractor import SQLExtractor
    e = SQLExtractor()
    stmt = e._parse_sql_statement("EXEC CICS LINK PROGRAM('DB2ONLN') COMMAREA(WS-X) LENGTH(100) END-EXEC", 1, "CICS")
    assert stmt is not None
    assert stmt.sql_type == "CICS_LINK"
    assert stmt.tables == []
    assert stmt.host_variables == []


def test_cics_extractor_assign():
    from core.sql_extractor import SQLExtractor
    e = SQLExtractor()
    stmt = e._parse_sql_statement("ASSIGN USERID(WS-USER-ID) RESP(SEC-RESPONSE-CODE)", 1, "CICS")
    assert stmt is not None
    assert stmt.sql_type == "CICS_ASSIGN"


def test_cics_extractor_handle_condition():
    from core.sql_extractor import SQLExtractor
    e = SQLExtractor()
    stmt = e._parse_sql_statement("HANDLE CONDITION ERROR(P999-ERROR-ROUTINE)", 1, "CICS")
    assert stmt is not None
    assert stmt.sql_type == "CICS_HANDLE_CONDITION"


def test_cics_extractor_send():
    from core.sql_extractor import SQLExtractor
    e = SQLExtractor()
    stmt = e._parse_sql_statement("SEND MAP('HISMAP') MAPSET('INQSET') ERASE", 1, "CICS")
    assert stmt is not None
    assert stmt.sql_type == "CICS_SEND"


def test_cics_extractor_delay():
    """EXEC CICS DELAY (e.g. in DB2RECV) -> CICS_DELAY."""
    from core.sql_extractor import SQLExtractor
    e = SQLExtractor()
    stmt = e._parse_sql_statement("EXEC CICS DELAY INTERVAL(5) END-EXEC", 1, "CICS")
    assert stmt is not None
    assert stmt.sql_type == "CICS_DELAY"


def test_cics_block_not_treated_as_sql():
    from core.sql_extractor import SQLExtractor
    e = SQLExtractor()
    # RETURN must not become SQL
    stmt = e._parse_sql_statement("RETURN", 1, "CICS")
    assert stmt.sql_type == "CICS_RETURN"
    stmt2 = e._parse_sql_statement("SELECT * FROM T", 1, "SQL")
    assert stmt2.sql_type == "SELECT"
    assert stmt2.tables


# ---- Enricher: link_programs extraction (Phase B) ----
def test_enricher_extract_link_programs_program_paren():
    from core.ir_enricher import IREnricher
    enricher = IREnricher()
    raw = "LINK PROGRAM('DB2ONLN') COMMAREA(WS-DB2-REQUEST) LENGTH(LENGTH OF WS-DB2-REQUEST)"
    names = enricher._extract_cics_link_programs(raw.upper())
    assert "DB2ONLN" in names


def test_enricher_extract_link_programs_multiple():
    from core.ir_enricher import IREnricher
    enricher = IREnricher()
    raw = "LINK PROGRAM('CURSMGR') COMMAREA(WS-CURSOR-REQUEST). LINK PROGRAM('DB2RECV')"
    names = enricher._extract_cics_link_programs(raw.upper())
    assert "CURSMGR" in names
    assert "DB2RECV" in names


def test_enricher_dialects_cics_populated(tmp_path):
    """Integration: preprocessed file with CICS RETURN and LINK PROGRAM -> IR has dialects.cics with commands and link_programs."""
    from core.ir_enricher import IREnricher
    ir_data = {
        "program_name": "INQHIST",
        "data_model": {"records": []},
        "io": {"files": []},
        "control_flow": {"entry_point": "MAIN", "paragraphs": []},
        "metadata": {},
        "uses_cics": True,
    }
    ir_path = tmp_path / "IR.json"
    ir_path.write_text(json.dumps(ir_data, indent=2))
    # Preprocessed with CICS markers (same format as real preprocessor)
    preprocessed = tmp_path / "INQHIST_preprocessed.cbl"
    preprocessed.write_text("""
       IDENTIFICATION DIVISION. PROGRAM-ID. INQHIST.
       PROCEDURE DIVISION.
      *> [CICS] EXEC CICS RETURN END-EXEC.
           CONTINUE.
      *> [CICS] EXEC CICS LINK PROGRAM('DB2ONLN')
      *> [CICS] COMMAREA(WS-DB2-REQUEST) LENGTH(100)
      *> [CICS] END-EXEC.
           CONTINUE.
           GOBACK.
    """)
    enricher = IREnricher()
    result = enricher.enrich_ir_with_sql(ir_path, preprocessed, output_path=ir_path)
    assert result is not None
    dialects = result.get("metadata", {}).get("dialects", {})
    cics = dialects.get("cics")
    assert cics is not None
    assert "commands" in cics
    assert len(cics["commands"]) >= 2  # RETURN and LINK
    assert "link_programs" in cics
    assert "DB2ONLN" in cics["link_programs"]


# ---- CICS summary builder (Phase D: enriched_manifest cics_summary) ----
def test_cics_summary_builder_empty():
    """No IRs with CICS -> empty list."""
    from core.cics_summary_builder import build_cics_summary
    with tempfile.TemporaryDirectory() as d:
        ir_dir = Path(d)
        ir1 = ir_dir / "NOCOB.json"
        ir1.write_text(json.dumps({"program_name": "NOCOB", "metadata": {"dialects": {}}}, indent=2))
        summary = build_cics_summary([ir1])
    assert summary == []


def test_cics_summary_builder_populated(tmp_path):
    """IRs with metadata.dialects.cics -> cics_summary entries with command_count and link_programs."""
    from core.cics_summary_builder import build_cics_summary
    ir1 = tmp_path / "INQHIST.json"
    ir1.write_text(json.dumps({
        "program_name": "INQHIST",
        "metadata": {
            "dialects": {
                "cics": {
                    "commands": [{"type": "CICS_RETURN", "line_number": 5}, {"type": "CICS_LINK", "line_number": 9}],
                    "link_programs": ["DB2ONLN"],
                }
            }
        },
    }, indent=2))
    ir2 = tmp_path / "OTHER.json"
    ir2.write_text(json.dumps({"program_name": "OTHER", "metadata": {"dialects": {}}}, indent=2))
    summary = build_cics_summary([ir1, ir2])
    assert len(summary) == 1
    assert summary[0]["program_name"] == "INQHIST"
    assert summary[0]["command_count"] == 2
    assert summary[0]["link_programs"] == ["DB2ONLN"]


def test_holistic_cics_capture(tmp_path):
    """
    Holistic check: enricher -> cics_summary -> blueprint -> dependency graph.
    Ensures CICS flows through IR, enriched_manifest.cics_summary, blueprint.cics_metadata,
    and project_dependency_graph CICS_LINK edges.
    """
    from core.ir_enricher import IREnricher
    from core.cics_summary_builder import build_cics_summary
    from core.blueprint_aggregator import build_blueprint, write_blueprint

    # 1) Produce IR with CICS (enricher)
    ir_data = {
        "program_name": "INQHIST",
        "source_file": "INQHIST.cbl",
        "metadata": {"dialects": {}},
    }
    ir_path = tmp_path / "IR.json"
    ir_path.write_text(json.dumps(ir_data, indent=2))
    preprocessed = tmp_path / "INQHIST_preprocessed.cbl"
    preprocessed.write_text("""
       IDENTIFICATION DIVISION. PROGRAM-ID. INQHIST.
       PROCEDURE DIVISION.
      *> [CICS] EXEC CICS RETURN END-EXEC.
           CONTINUE.
      *> [CICS] EXEC CICS LINK PROGRAM('DB2ONLN')
      *> [CICS] COMMAREA(WS-DB2-REQUEST) LENGTH(100)
      *> [CICS] END-EXEC.
           CONTINUE.
           GOBACK.
    """)
    enricher = IREnricher()
    result = enricher.enrich_ir_with_sql(ir_path, preprocessed, output_path=ir_path)
    assert result is not None
    cics = (result.get("metadata") or {}).get("dialects", {}).get("cics")
    assert cics and "DB2ONLN" in (cics.get("link_programs") or [])

    # 2) cics_summary from IRs
    summary = build_cics_summary([ir_path])
    assert len(summary) == 1
    assert summary[0]["program_name"] == "INQHIST"
    assert summary[0]["command_count"] >= 2
    assert "DB2ONLN" in summary[0]["link_programs"]

    # 3) Blueprint has cics_metadata for this program
    enriched_manifest = {"classes": [{"name": "INQHIST"}], "project_metadata": {}}
    classification_report = {"control_flow_patterns": {}}
    blueprint = build_blueprint(
        enriched_manifest=enriched_manifest,
        classification_report=classification_report,
        variable_registry=None,
        ir_files=[ir_path],
        project_dependency_graph=None,
    )
    assert "cics_metadata" in blueprint
    assert "INQHIST" in blueprint["cics_metadata"]
    assert blueprint["cics_metadata"]["INQHIST"].get("link_programs") == ["DB2ONLN"]

    # 4) Dependency graph has CICS_LINK edge
    from modules.batch.services.cross_file_dependency_resolver import CrossFileDependencyResolver
    graph_dir = tmp_path / "analysis"
    graph_dir.mkdir(parents=True, exist_ok=True)
    resolver = CrossFileDependencyResolver()
    resolve_result = resolver.resolve_dependencies([ir_path], graph_dir)
    assert resolve_result.get("success") is True
    graph_path = graph_dir / "project_dependency_graph.json"
    assert graph_path.exists()
    with open(graph_path, "r") as f:
        graph_data = json.load(f)
    edges = graph_data.get("edges") or []
    cics_links = [e for e in edges if e.get("type") == "CICS_LINK"]
    assert any(e.get("to") == "DB2ONLN" and e.get("from") == "INQHIST" for e in cics_links)
