"""
Tests for _classify_node() fallback (RCA Artifact Gaps - PDG programs typed as copybook).
Ensures programs with 0 paragraphs but CICS/LINKAGE/many-records heuristics get type program/subroutine.
"""
import pytest

from modules.batch.services.cross_file_dependency_resolver import CrossFileDependencyResolver


@pytest.fixture
def resolver():
    return CrossFileDependencyResolver()


def _make_ir(paragraphs=None, uses_cics=False, has_linkage=False, record_count=0):
    """Build minimal IR dict for _classify_node tests."""
    ir = {
        "control_flow": {"paragraphs": paragraphs or []},
        "data_model": {"records": [{"name": f"REC{i}", "metadata": {}} for i in range(record_count)]},
    }
    if has_linkage and record_count > 0:
        ir["data_model"]["records"][0]["metadata"]["section"] = "LINKAGE"
    if uses_cics:
        ir["metadata"] = {"dialects": {"cics": {"commands": ["RETURN"], "link_programs": []}}}
    return ir


def test_classify_node_empty_paragraphs_with_cics_returns_program(resolver):
    """Empty paragraphs + CICS -> program."""
    ir = _make_ir(paragraphs=[], uses_cics=True, record_count=1)
    assert resolver._classify_node(ir) == "program"


def test_classify_node_empty_paragraphs_with_linkage_returns_subroutine(resolver):
    """Empty paragraphs + LINKAGE record -> subroutine."""
    ir = _make_ir(paragraphs=[], has_linkage=True, record_count=3)
    assert resolver._classify_node(ir) == "subroutine"


def test_classify_node_empty_paragraphs_with_many_records_returns_program(resolver):
    """Empty paragraphs + 10 records (no CICS/LINKAGE) -> program."""
    ir = _make_ir(paragraphs=[], record_count=10)
    assert resolver._classify_node(ir) == "program"


def test_classify_node_empty_paragraphs_few_records_returns_copybook(resolver):
    """Empty paragraphs + 1 record, no CICS/LINKAGE -> copybook."""
    ir = _make_ir(paragraphs=[], record_count=1)
    assert resolver._classify_node(ir) == "copybook"


def test_classify_node_non_empty_paragraphs_returns_program(resolver):
    """Non-empty paragraphs -> existing logic (program)."""
    ir = _make_ir(paragraphs=[{"name": "MAIN", "statements": []}], record_count=2)
    assert resolver._classify_node(ir) == "program"


def test_classify_node_external_references_cics(resolver):
    """CICS via external_references (not dialects) -> program."""
    ir = _make_ir(paragraphs=[], record_count=1)
    ir["external_references"] = [{"type": "CICS_COMMAND"}]
    assert resolver._classify_node(ir) == "program"


def test_classify_node_five_records_threshold(resolver):
    """Exactly 5 records -> program (threshold met)."""
    ir = _make_ir(paragraphs=[], record_count=5)
    assert resolver._classify_node(ir) == "program"


def test_classify_node_four_records_no_heuristics_returns_copybook(resolver):
    """4 records, no CICS/LINKAGE -> copybook (below threshold)."""
    ir = _make_ir(paragraphs=[], record_count=4)
    assert resolver._classify_node(ir) == "copybook"
