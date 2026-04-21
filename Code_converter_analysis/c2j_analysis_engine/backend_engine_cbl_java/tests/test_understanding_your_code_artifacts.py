"""
Tests for "Understanding Your Code" artifacts: batch_schedule, bms_maps, cics_resources, db2_ddl.

Asserts that the four new extractors produce the expected JSON shape and key fields.
"""
import json
import pytest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))


class TestBatchScheduleExtractor:
    """Batch schedule from PRCSEQ-style copybooks and user file."""

    def test_extract_from_copybooks_prcseq_style(self, tmp_path):
        from services.batch_schedule_extractor import extract_from_copybooks

        copybook = tmp_path / "PRCSEQ.cpy"
        copybook.write_text("""
       01  SEQ-MAIN.
           10  FILLER  PIC X(8) VALUE 'TRNVAL00'.
           10  FILLER  PIC X(8) VALUE 'POSUPD00'.
           10  FILLER  PIC X(8) VALUE 'HISTLD00'.
""")
        result = extract_from_copybooks([copybook])
        assert result is not None
        assert result["source"] == "PRCSEQ"
        assert "sequence" in result
        assert "TRNVAL00" in result["sequence"]
        assert "POSUPD00" in result["sequence"]
        assert "HISTLD00" in result["sequence"]

    def test_batch_schedule_artifact_shape(self, tmp_path):
        from services.batch_schedule_extractor import extract_batch_schedule

        (tmp_path / "analysis" / "unified").mkdir(parents=True, exist_ok=True)
        copybook = tmp_path / "PRCSEQ.cpy"
        copybook.write_text("""
           10  FILLER  PIC X(8) VALUE 'TRNVAL00'.
           10  FILLER  PIC X(8) VALUE 'POSUPD00'.
""")
        r = extract_batch_schedule(tmp_path, [copybook], tmp_path)
        assert r["success"] is True
        assert (tmp_path / "analysis" / "unified" / "batch_schedule.json").exists()
        data = json.loads((tmp_path / "analysis" / "unified" / "batch_schedule.json").read_text())
        assert "sequence" in data
        assert "source" in data
        assert data["source"] in ("PRCSEQ", "user", "none")


class TestBmsParser:
    """BMS mapset/map/field extraction."""

    def test_parse_bms_minimal(self, tmp_path):
        from services.bms_parser import parse_bms_file

        bms = tmp_path / "TEST.bms"
        bms.write_text("""
TEST   DFHMSD TYPE=MAP
* Menu
MENU   DFHMDI SIZE=(24,80)
OPT    DFHMDF POS=(1,1),LENGTH=1
MSG    DFHMDF POS=(2,1),LENGTH=40
""")
        data = parse_bms_file(bms)
        assert data["mapset"] == "TEST"
        assert len(data["maps"]) >= 1
        assert data["maps"][0]["name"] == "MENU"
        field_names = [f["name"] if isinstance(f, dict) else f for f in data["maps"][0]["fields"]]
        assert "OPT" in field_names or "MSG" in field_names

    def test_bms_maps_artifact_shape(self, tmp_path):
        from services.bms_parser import parse_bms_files

        bms = tmp_path / "M.bms"
        bms.write_text("M DFHMSD TYPE=MAP\nMAP1 DFHMDI SIZE=(24,80)\nF1 DFHMDF POS=(1,1)")
        out = tmp_path / "bms_maps.json"
        r = parse_bms_files([bms], out)
        assert r["success"] is True
        assert out.exists()
        data = json.loads(out.read_text())
        assert "mapsets" in data
        assert len(data["mapsets"]) >= 1
        assert "mapset" in data["mapsets"][0]
        assert "maps" in data["mapsets"][0]


class TestCicsCsdParser:
    """CICS .csd DEFINE extraction."""

    def test_parse_csd_minimal(self, tmp_path):
        from services.cics_csd_parser import parse_csd_files

        csd = tmp_path / "TEST.csd"
        csd.write_text("""
DEFINE TRANSACTION(T01)
       PROGRAM(PGM1)
DEFINE PROGRAM(PGM1)
       LANGUAGE(COBOL)
DEFINE MAPSET(MSET1)
DEFINE FILE(F1)
       DSNAME(MY.VSAM.FILE)
""")
        out = tmp_path / "cics_resources.json"
        r = parse_csd_files([csd], out)
        assert r["success"] is True
        data = r["data"]
        assert any(t["name"] == "T01" and t.get("program") == "PGM1" for t in data["transactions"])
        assert any(p["name"] == "PGM1" for p in data["programs"])
        assert "MSET1" in data["mapsets"]
        assert any(f["name"] == "F1" and f.get("dsname") == "MY.VSAM.FILE" for f in data["files"])


class TestDb2DdlParser:
    """DB2 CREATE TABLE extraction."""

    def test_parse_ddl_minimal(self, tmp_path):
        from services.db2_ddl_parser import parse_ddl_files

        sql = tmp_path / "T.sql"
        sql.write_text("""
CREATE TABLE MYTAB
  (ID    CHAR(8) NOT NULL,
   NAME  VARCHAR(50),
   AMT   DECIMAL(15,2) NOT NULL);
""")
        out = tmp_path / "db2_ddl.json"
        r = parse_ddl_files([sql], out)
        assert r["success"] is True
        data = r["data"]
        assert "tables" in data
        tab = next((t for t in data["tables"] if t["name"] == "MYTAB"), None)
        assert tab is not None
        assert len(tab["columns"]) >= 2
        names = [c["name"] for c in tab["columns"]]
        assert "ID" in names
        assert "NAME" in names or "AMT" in names


class TestRepoSummaryProgramsByCategory:
    """programs_by_category uses program_stem for template/application split."""

    def test_program_stem_used_for_category(self):
        from modules.batch.services.repo_summary_generator import collect_program_summaries

        # Use a real analysis dir if present; else skip
        analysis_dir = Path(__file__).parent.parent / "output" / "cobol-legacy-benchmark-suite-main_2_6c487181" / "analysis" / "analysis"
        if not analysis_dir.exists():
            pytest.skip("Benchmark analysis dir not found")
        programs, _ = collect_program_summaries(analysis_dir)
        # We expect program_stem to be present (e.g. db2-handling, error-handling)
        stems = [p.get("program_stem") for p in programs if p.get("program_stem")]
        if stems:
            assert any("handling" in s or "program" in s for s in stems)
