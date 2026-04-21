"""
RCA Implementation - Unit Tests (Step 8: Testing Strategy)

Covers Phase 1-4 fixes from IMPLEMENTATION_STRATEGY_RCA.md:
- Phase 1: _record_layout_signature, _records_have_same_layout, entity lookup
- Phase 2: _detect_program_type, CICS/SQL stype in ir_enricher
- Phase 3: cobol_to_java_class_name, copybook resolution, EVALUATE branches
- Phase 4: JCL TSO parsing, field equivalence, BY REFERENCE infos
"""
import pytest
import json
from pathlib import Path

# Add parent for imports
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))


class TestPhase3Naming:
    """Phase 3: cobol_to_java_class_name, cobol_to_java_field_name"""

    def test_cobol_to_java_class_name(self):
        from utils.cobol_java_naming import cobol_to_java_class_name
        assert cobol_to_java_class_name("MATH-REQUEST") == "MathRequest"
        assert cobol_to_java_class_name("ACCOUNT-RECORD") == "AccountRecord"
        assert cobol_to_java_class_name("CUSTOMER-RECORD") == "CustomerRecord"
        assert cobol_to_java_class_name("ORDSTRUC") == "Ordstruc"

    def test_cobol_to_java_field_name(self):
        from utils.cobol_java_naming import cobol_to_java_field_name
        assert cobol_to_java_field_name("ACCT-NUMBER") == "acctNumber"
        assert cobol_to_java_field_name("WS-CUSTOMER-NAME") == "wsCustomerName"
        assert cobol_to_java_field_name("STATUS-CODE") == "statusCode"


class TestPhase2ProgramType:
    """Phase 2: _detect_program_type with subprogram, batch, CLI"""

    def test_subprogram_detection(self):
        from core.rule_based_summarizer import _is_subprogram
        project_graph = {
            "edges": [
                {"from": "DATEDAYS", "to": "DATECALC", "type": "CALL"},
            ]
        }
        assert _is_subprogram("DATECALC", {}, project_graph) is True
        assert _is_subprogram("DATEDAYS", {}, project_graph) is False

    def test_detect_program_type_subprogram(self):
        from core.rule_based_summarizer import _detect_program_type
        ir = {"program_name": "DATECALC", "metadata": {}, "io": {"files": []}}
        stmt_counts = {}
        dep_graph = {"calls": {"DATECALC": []}}
        project_graph = {"edges": [{"from": "DATEDAYS", "to": "DATECALC", "type": "CALL"}]}
        t = _detect_program_type(ir, stmt_counts, dep_graph, project_graph)
        assert t == "SUBPROGRAM"

    def test_detect_program_type_batch(self):
        from core.rule_based_summarizer import _detect_program_type
        ir = {
            "program_name": "ORDINV",
            "metadata": {},
            "io": {"files": [{"name": "INFILE", "role": "INPUT"}, {"name": "OUT", "role": "OUTPUT"}]},
        }
        t = _detect_program_type(ir, {}, None, None)
        assert t == "BATCH"


class TestPhase2EvaluateBranches:
    """Phase 3/Issue 8: EVALUATE branch count"""

    def test_count_evaluate_branches(self):
        from core.rule_based_summarizer import _count_statement_types
        ir = {
            "control_flow": {
                "paragraphs": [
                    {
                        "statements": [
                            {
                                "stype": "EVALUATE",
                                "data": {
                                    "when_clauses": [
                                        {"condition": "A", "statements": []},
                                        {"condition": "B", "statements": []},
                                        {"condition": "C", "statements": []},
                                    ]
                                },
                            },
                        ]
                    }
                ]
            }
        }
        counts = _count_statement_types(ir)
        assert counts.get("EVALUATE_BRANCHES") == 3
        assert counts.get("EVALUATE") == 1


class TestPhase1Layout:
    """Phase 1: Layout signature and record comparison"""

    def test_record_layout_signature(self):
        from modules.generation.services.field_enrichment_service import FieldEnrichmentService
        svc = FieldEnrichmentService()
        rec = {
            "fields": [
                {"name": "A", "level": 5},
                {"name": "B", "level": 5},
            ]
        }
        sig = svc._record_layout_signature(rec, "REC1")
        assert "A:5" in sig
        assert "B:5" in sig

    def test_records_have_same_layout(self):
        from modules.generation.services.field_enrichment_service import FieldEnrichmentService
        svc = FieldEnrichmentService()
        r1 = {"fields": [{"name": "X", "level": 5}]}
        r2 = {"fields": [{"name": "X", "level": 5}]}
        assert svc._records_have_same_layout(r1, r2, "R") is True
        r3 = {"fields": [{"name": "Y", "level": 5}]}
        assert svc._records_have_same_layout(r1, r3, "R") is False


class TestPhase4JCLTSO:
    """Phase 4/Issue 9: TSO DSN RUN PROGRAM parsing"""

    def test_parse_tso_dsn_programs(self):
        from services.jcl_metadata_extractor import JCLMetadataExtractor
        ext = JCLMetadataExtractor()
        lines = ["DSN SYSTEM(DB2P)", "RUN PROGRAM(MYCOBPGM)", "END"]
        progs = ext._parse_tso_dsn_programs(lines)
        assert "MYCOBPGM" in progs

    def test_parse_tso_dsn_multiple(self):
        from services.jcl_metadata_extractor import JCLMetadataExtractor
        ext = JCLMetadataExtractor()
        lines = ["RUN PROGRAM(PGM1)", "RUN PROGRAM(PGM2)"]
        progs = ext._parse_tso_dsn_programs(lines)
        assert "PGM1" in progs
        assert "PGM2" in progs


class TestPhase4FieldEquivalence:
    """Phase 4/Issue 12: field_equivalence_map"""

    def test_fields_semantically_equal_with_map(self):
        from modules.generation.services.field_enrichment_service import FieldEnrichmentService
        svc = FieldEnrichmentService()
        eq_map = {"ACCT-KEY": "ACCT-NUMBER"}
        f1 = {"level": 5, "mapped_from_field": "ACCT-NUMBER", "pic": "9(10)"}
        f2 = {"level": 5, "mapped_from_field": "ACCT-KEY", "pic": "9(10)"}
        assert svc._fields_semantically_equal(f1, f2, True, eq_map) is True


class TestPhase4IRCompacter:
    """Phase 4/Issue 11: IR compact format"""

    def test_compact_ir_factors_pic_details(self):
        from core.ir_compacter import compact_ir
        import copy
        ir = {
            "program_name": "TEST",
            "data_model": {
                "records": [
                    {
                        "name": "R1",
                        "fields": [
                            {
                                "name": "F1",
                                "metadata": {"pic_details": {"original": "9(10)", "signed": False}},
                            },
                            {
                                "name": "F2",
                                "metadata": {"pic_details": {"original": "9(10)", "signed": False}},
                            },
                        ],
                    }
                ]
            },
        }
        compact = compact_ir(copy.deepcopy(ir))
        assert "_shared" in compact
        assert "pic_details" in compact["_shared"]
        assert len(compact["_shared"]["pic_details"]) == 1
        assert compact["data_model"]["records"][0]["fields"][0]["metadata"].get("pic_details_id")
        assert compact["data_model"]["records"][0]["fields"][0]["metadata"].get("pic_details") is None
