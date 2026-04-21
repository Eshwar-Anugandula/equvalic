"""Gate 0 IR validation and Gate D feedback helpers."""

from pathlib import Path

from core.gate_0_ir_validator import validate_ir_program, validate_ir_corpus
from core.gate_d_feedback import (
    build_gate_d_feedback_payload,
    format_gate_d_feedback_for_llm,
    extract_top_error_patterns_from_log,
)


def test_validate_ir_rejects_empty_paragraphs():
    bad = {"procedure_division": {}, "control_flow": {}}
    errs = validate_ir_program("P1", bad)
    assert any("paragraphs" in e.lower() for e in errs)


def test_validate_ir_accepts_minimal_paragraphs():
    ok_ir = {
        "procedure_division": {"paragraphs": [{"name": "A", "statements": []}]},
    }
    assert validate_ir_program("P1", ok_ir) == []


def test_validate_ir_corpus_tuple():
    ok, errs = validate_ir_corpus(
        {"A": {"procedure_division": {"paragraphs": [{"name": "X"}]}}}
    )
    assert ok and not errs


def test_gate_d_feedback_payload_has_prompt_text(tmp_path: Path):
    log = tmp_path / "compilation.log"
    log.write_text("[ERROR] /foo/Bar.java:1: cannot find symbol\n", encoding="utf-8")
    p = build_gate_d_feedback_payload(
        pipeline_run_id="run-1",
        gate_d_report={"path": "legacy_integration", "healing_iterations": 2},
        compilation_report={},
        output_dir=tmp_path,
    )
    assert p.get("prompt_text") or format_gate_d_feedback_for_llm(p)


def test_extract_patterns_from_log(tmp_path: Path):
    log = tmp_path / "compilation.log"
    log.write_text(
        "[ERROR] /x/a.java:1: error: bad\n[ERROR] /x/a.java:1: error: bad\n",
        encoding="utf-8",
    )
    pat = extract_top_error_patterns_from_log(log, limit=5)
    assert pat and pat[0]["count"] >= 1
