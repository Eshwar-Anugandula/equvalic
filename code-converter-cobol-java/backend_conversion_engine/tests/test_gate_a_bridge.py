"""Tests for Gate A -> Gate B Bridge: per-program artifact slicing and Gate A signature collection."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from core.gate_a_bridge import (
    build_program_artifact_context,
    build_gate_a_signatures,
    ProgramArtifactContext,
    GateASignatures,
)


# ── Helpers ──

def _empty_args(**overrides):
    defaults = dict(
        program_name="TESTPROG",
        ir_data={},
        cics_resources={},
        bms_maps={},
        bms_maps_flat={},
        batch_schedule={},
        jcl_metadata={},
        db2_ddl={},
    )
    defaults.update(overrides)
    return defaults


# ═══════════════════════════════════════════════════════════════
# Part 1: build_program_artifact_context
# ═══════════════════════════════════════════════════════════════

def test_empty_artifacts_produce_empty_context():
    ctx = build_program_artifact_context(**_empty_args())
    assert ctx.is_empty()


def test_cics_transactions_scoped_to_program():
    cics = {
        "transactions": [
            {"name": "PINQ", "program": "TESTPROG"},
            {"name": "PUPD", "program": "OTHERPROG"},
        ],
        "programs": [],
        "mapsets": [],
        "files": [],
    }
    ctx = build_program_artifact_context(**_empty_args(cics_resources=cics))
    assert len(ctx.cics_transactions) == 1
    assert ctx.cics_transactions[0]["name"] == "PINQ"


def test_cics_transaction_case_insensitive():
    cics = {"transactions": [{"name": "T1", "program": "testprog"}]}
    ctx = build_program_artifact_context(**_empty_args(cics_resources=cics))
    assert len(ctx.cics_transactions) == 1


def test_bms_maps_scoped_to_program():
    flat = {
        "INQMAP": {
            "map_name": "INQMAP",
            "mapset_name": "INQSET",
            "dto_class": "InqmapMapDto",
            "fields": [{"name": "acctId", "getter": "getAcctId", "setter": "setAcctId"}],
            "programs": {"TESTPROG"},
        },
        "UPDMAP": {
            "map_name": "UPDMAP",
            "mapset_name": "UPDSET",
            "dto_class": "UpdmapMapDto",
            "fields": [],
            "programs": {"OTHERPROG"},
        },
    }
    ctx = build_program_artifact_context(**_empty_args(bms_maps_flat=flat))
    assert len(ctx.bms_maps) == 1
    assert ctx.bms_maps[0]["dto_class"] == "InqmapMapDto"


def test_jcl_metadata_scoped_to_program():
    jcl_meta = {
        "TESTPROG": {
            "programs_called": [{"step": "STEP1", "program": "TESTPROG"}],
            "datasets": [{"dd_name": "INFILE", "dataset": "PROD.DATA", "disposition": "SHR"}],
        }
    }
    ctx = build_program_artifact_context(**_empty_args(jcl_metadata=jcl_meta))
    assert ctx.jcl_step_name == "STEP1"
    assert len(ctx.jcl_datasets) == 1
    assert ctx.jcl_datasets[0]["dd_name"] == "INFILE"


def test_db2_tables_scoped_to_program_sql():
    ir_data = {
        "control_flow": {
            "paragraphs": [{
                "name": "MAIN",
                "statements": [{
                    "data": {
                        "parsed_sql": {"tables": ["CUSTOMER"]},
                        "original_sql": "SELECT * FROM CUSTOMER",
                    }
                }]
            }]
        }
    }
    ddl = {
        "tables": [
            {"name": "CUSTOMER", "columns": [{"name": "ID", "type": "INTEGER", "nullable": False}]},
            {"name": "AUDIT_LOG", "columns": [{"name": "LOG_ID", "type": "BIGINT", "nullable": False}]},
        ]
    }
    ctx = build_program_artifact_context(**_empty_args(ir_data=ir_data, db2_ddl=ddl))
    assert len(ctx.db2_tables) == 1
    assert ctx.db2_tables[0]["name"] == "CUSTOMER"


# ═══════════════════════════════════════════════════════════════
# Part 2: build_gate_a_signatures
# ═══════════════════════════════════════════════════════════════

def test_empty_inputs_produce_empty_signatures():
    sigs = build_gate_a_signatures(
        "TESTPROG", {}, [], [], [], {}, {}
    )
    assert sigs.is_empty()


def test_bms_dto_signatures_scoped():
    flat = {
        "INQMAP": {
            "map_name": "INQMAP",
            "dto_class": "InqmapMapDto",
            "fields": [{"name": "acctId", "getter": "getAcctId", "setter": "setAcctId"}],
            "programs": {"TESTPROG"},
        },
    }
    sigs = build_gate_a_signatures("TESTPROG", flat, [], [], [], {}, {})
    assert "INQMAP" in sigs.bms_dtos
    assert sigs.bms_dtos["INQMAP"]["class_name"] == "InqmapMapDto"


def test_repository_signatures_from_file_section():
    entities = [{"name": "Customer", "type": "DOMAIN"}]
    repos = ["CustomerRepository"]
    sigs = build_gate_a_signatures("TESTPROG", {}, entities, repos, [], {}, {})
    assert "Customer" in sigs.repositories
    assert sigs.repositories["Customer"]["class_name"] == "CustomerRepository"
    assert "findById" in sigs.repositories["Customer"]["methods"]


def test_sql_entity_signatures():
    sql_entities = [{
        "table_name": "DAILY_SALES",
        "class_name": "DailySales",
        "columns": [
            {"name": "SALE_ID", "java_name": "saleId", "type": "Long"},
            {"name": "AMOUNT", "java_name": "amount", "type": "java.math.BigDecimal"},
        ]
    }]
    sql_repo_methods = {
        "DailySalesRepository": [{"name": "findBySaleDate"}, {"name": "sumByRegion"}]
    }
    sigs = build_gate_a_signatures("TESTPROG", {}, [], [], sql_entities, sql_repo_methods, {})
    assert "DAILY_SALES" in sigs.sql_entities
    assert sigs.sql_entities["DAILY_SALES"]["class_name"] == "DailySales"
    assert "DailySales" in sigs.repositories
    assert "findBySaleDate" in sigs.repositories["DailySales"]["methods"]


def test_cics_exceptions_present_when_transactions_exist():
    cics = {"transactions": [{"name": "T1", "program": "P1"}]}
    sigs = build_gate_a_signatures("TESTPROG", {}, [], [], [], {}, cics)
    assert "CicsException" in sigs.cics_exceptions
    assert len(sigs.cics_exceptions) >= 3


def test_cics_exceptions_absent_when_no_transactions():
    sigs = build_gate_a_signatures("TESTPROG", {}, [], [], [], {}, {})
    assert len(sigs.cics_exceptions) == 0


def test_utility_class_names_in_signatures():
    sigs = build_gate_a_signatures(
        "TESTPROG", {}, [], [], [], {}, {},
        utility_class_names=["BusinessException", "CobolMath", "BusinessException"],
    )
    assert sigs.utility_classes == ["BusinessException", "CobolMath"]
    assert not sigs.is_empty()
