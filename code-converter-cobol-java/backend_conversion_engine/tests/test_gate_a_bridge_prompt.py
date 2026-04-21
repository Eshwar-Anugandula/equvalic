"""Tests for Gate A Bridge prompt sections in PromptBuilder."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from utils.prompt_builder import PromptBuilder
from core.gate_a_bridge import ProgramArtifactContext, GateASignatures


def _pb():
    return PromptBuilder()


# ── _build_artifact_context_section ──

def test_artifact_section_empty_when_no_context():
    pb = _pb()
    assert pb._build_artifact_context_section({}) == ""


def test_artifact_section_empty_when_context_is_empty():
    pb = _pb()
    ctx = ProgramArtifactContext()
    assert pb._build_artifact_context_section({'program_artifact_context': ctx}) == ""


def test_artifact_section_includes_cics_transactions():
    pb = _pb()
    ctx = ProgramArtifactContext(
        cics_transactions=[{"name": "PINQ", "program": "INQONLN"}]
    )
    result = pb._build_artifact_context_section({'program_artifact_context': ctx})
    assert "PINQ" in result
    assert "CICS Transactions" in result


def test_artifact_section_includes_bms_maps():
    pb = _pb()
    ctx = ProgramArtifactContext(
        bms_maps=[{
            "map_name": "INQMAP",
            "dto_class": "InqmapMapDto",
            "fields": [{"name": "acctId", "getter": "getAcctId", "setter": "setAcctId"}],
        }]
    )
    result = pb._build_artifact_context_section({'program_artifact_context': ctx})
    assert "INQMAP" in result
    assert "InqmapMapDto" in result
    assert "getAcctId" in result


def test_artifact_section_includes_jcl():
    pb = _pb()
    ctx = ProgramArtifactContext(
        jcl_step_name="STEP1",
        jcl_datasets=[{"dd_name": "INFILE", "dataset": "PROD.DATA", "disposition": "SHR"}],
    )
    result = pb._build_artifact_context_section({'program_artifact_context': ctx})
    assert "STEP1" in result
    assert "INFILE" in result


def test_artifact_section_includes_db2_tables():
    pb = _pb()
    ctx = ProgramArtifactContext(
        db2_tables=[{
            "name": "CUSTOMER",
            "columns": [
                {"name": "ID", "type": "INTEGER", "nullable": False},
                {"name": "NAME", "type": "VARCHAR(50)", "nullable": True},
            ]
        }]
    )
    result = pb._build_artifact_context_section({'program_artifact_context': ctx})
    assert "CUSTOMER" in result
    assert "INTEGER" in result
    assert "NOT NULL" in result


# ── _build_gate_a_signatures_section ──

def test_signatures_section_empty_when_no_sigs():
    pb = _pb()
    assert pb._build_gate_a_signatures_section({}) == ""


def test_signatures_section_empty_when_sigs_empty():
    pb = _pb()
    sigs = GateASignatures()
    assert pb._build_gate_a_signatures_section({'gate_a_signatures': sigs}) == ""


def test_signatures_section_includes_bms_dtos():
    pb = _pb()
    sigs = GateASignatures(
        bms_dtos={"INQMAP": {
            "class_name": "InqmapMapDto",
            "fields": [{"name": "acctId", "getter": "getAcctId", "setter": "setAcctId"}],
        }}
    )
    result = pb._build_gate_a_signatures_section({'gate_a_signatures': sigs})
    assert "InqmapMapDto" in result
    assert "getAcctId" in result
    assert "GATE A OUTPUT" in result


def test_signatures_section_includes_repositories():
    pb = _pb()
    sigs = GateASignatures(
        repositories={"Customer": {
            "class_name": "CustomerRepository",
            "methods": ["findById", "save"],
        }}
    )
    result = pb._build_gate_a_signatures_section({'gate_a_signatures': sigs})
    assert "CustomerRepository" in result
    assert "findById" in result


def test_signatures_section_includes_sql_entities():
    pb = _pb()
    sigs = GateASignatures(
        sql_entities={"DAILY_SALES": {
            "class_name": "DailySales",
            "columns": [{"name": "SALE_ID", "java_name": "saleId", "type": "Long"}],
        }}
    )
    result = pb._build_gate_a_signatures_section({'gate_a_signatures': sigs})
    assert "DailySales" in result
    assert "saleId:Long" in result


def test_signatures_section_includes_cics_exceptions():
    pb = _pb()
    sigs = GateASignatures(
        cics_exceptions=["CicsException", "CicsFileException"]
    )
    result = pb._build_gate_a_signatures_section({'gate_a_signatures': sigs})
    assert "CicsException" in result
    assert "CicsFileException" in result


def test_signatures_section_includes_utility_classes():
    pb = _pb()
    sigs = GateASignatures(utility_classes=["BusinessException", "CobolMath"])
    result = pb._build_gate_a_signatures_section({'gate_a_signatures': sigs})
    assert "BusinessException" in result
    assert "CobolMath" in result
    assert "Phase 2" in result
