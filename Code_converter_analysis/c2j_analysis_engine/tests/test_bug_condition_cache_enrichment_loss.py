"""
Bug Condition Exploration Test — Enrichment Data Lost After Cache Expiry

**Validates: Requirements 1.1, 1.2, 1.3, 1.4**

This test is EXPECTED TO FAIL on unfixed code. Failure confirms the bug exists:
after the 5-minute cache TTL expires, get_conversion_status() regenerates from
analysis artifacts only, discarding conversion_health_card, gate stages, and
accurate output_counts.
"""
import json
import os
import sys
import time
from pathlib import Path

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

# ---------------------------------------------------------------------------
# Path setup so we can import the service under test
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).parent.parent / "backend_engine_cbl_java"))

from services.conversion_status_service import ConversionStatusService


# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------

_program_name_st = st.from_regex(r"[A-Z]{3,8}[0-9]{0,2}", fullmatch=True)


def _create_analysis_artifacts(batch_dir: Path) -> None:
    """Create the four required analysis artifact sub-directories."""
    for sub in ("ast", "ir", "summary", "preprocessed"):
        d = batch_dir / sub
        d.mkdir(parents=True, exist_ok=True)
        # Each dir needs at least one file so _check_artifact_status → "success"
        if sub == "ir":
            ir_data = {"metadata": {"sql_statements": []}}
            (d / "IR.json").write_text(json.dumps(ir_data), encoding="utf-8")
        elif sub == "preprocessed":
            (d / "PROG.cbl").write_text("IDENTIFICATION DIVISION.", encoding="utf-8")
        elif sub == "summary":
            (d / "PROG_summary.json").write_text(
                json.dumps({"status": "ok"}), encoding="utf-8"
            )
        else:
            (d / "placeholder.json").write_text("{}", encoding="utf-8")


def _create_source_file(sources_dir: Path, prog_name: str) -> None:
    """Create a COBOL source file so the reconciliation logic finds it."""
    sources_dir.mkdir(parents=True, exist_ok=True)
    (sources_dir / f"{prog_name}.cbl").write_text(
        "IDENTIFICATION DIVISION.", encoding="utf-8"
    )


def _create_conversion_report(
    conv_output_dir: Path,
    prog_name: str,
    compilation_status: str = "FAIL",
    error_count: int = 4,
) -> None:
    """Create a minimal conversion_report.json with compilation data."""
    errors = [{"message": f"error {i}"} for i in range(error_count)]
    report = {
        "compilation_report": {
            "programs": {
                prog_name: {
                    "compilation_status": compilation_status,
                    "compilation_errors": error_count,
                    "errors": errors,
                    "healing_attempts": 2,
                }
            }
        },
        "program_outcomes": {
            prog_name: {
                "stop_ship": False,
            }
        },
        "dashboard": {
            "per_program": {
                prog_name: {
                    "gate_b": {"stub_count": 0, "stubbed_methods": []},
                    "llm_calls": 3,
                }
            }
        },
        "gate_d_maven_compile_ok": False,
        "ir_program_keys": [prog_name],
    }
    conv_output_dir.mkdir(parents=True, exist_ok=True)
    (conv_output_dir / "conversion_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )


def _create_testing_report(conv_output_dir: Path, output: str, success: bool = False) -> None:
    """Create a minimal testing_report.json with Maven output."""
    report = {
        "test_result": {
            "success": success,
            "return_code": 1 if not success else 0,
            "output": output,
            "tests_run": 1,
            "failures": 0 if success else 1,
            "errors": 0 if success else 1,
        }
    }
    conv_output_dir.mkdir(parents=True, exist_ok=True)
    (conv_output_dir / "testing_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )


def _create_pointer_file(
    project_dir: Path, conv_output_dir: Path, project_id: str = "test"
) -> None:
    """Create conversion_output_pointer.json in the analysis directory."""
    pointer_path = project_dir / "analysis" / "conversion_output_pointer.json"
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    pointer_data = {
        "output_dir": str(conv_output_dir),
        "project_id": project_id,
    }
    pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")


def _expire_cache(project_dir: Path) -> None:
    """Set conversion_status.json mtime to >5 minutes ago."""
    status_file = project_dir / "analysis" / "conversion_status.json"
    if status_file.is_file():
        old_time = time.time() - 400  # 6 min 40 s ago
        os.utime(str(status_file), (old_time, old_time))


# ---------------------------------------------------------------------------
# Property 1: Bug Condition — Enrichment Data Lost After Cache Expiry
# ---------------------------------------------------------------------------

@settings(
    max_examples=5,
    deadline=30_000,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(prog_name=_program_name_st)
def test_enrichment_preserved_after_cache_expiry(tmp_path_factory, prog_name: str):
    """
    **Validates: Requirements 1.1, 1.2, 1.3, 1.4**

    Property 1: Bug Condition — Enrichment Data Lost After Cache Expiry

    For any project where:
      - analysis artifacts exist for a program
      - a conversion_report.json records compilation_status = "FAIL"
      - the status has been enriched via enrich_with_conversion_health_card()
      - the cache TTL has expired (>5 min)

    Calling get_conversion_status() SHOULD return a status that still contains:
      1. "conversion_health_card" key
      2. Per-file stages including "Compilation (Gate D)"
      3. output_counts["partial"] > 0

    On UNFIXED code this test WILL FAIL — confirming the bug.
    """
    tmp_path = tmp_path_factory.mktemp("proj")
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    conv_output_dir = tmp_path / "conversion_output"

    # 1. Create analysis artifacts for the program
    batch_dir = project_dir / "analysis" / "analysis" / f"batch_{prog_name}"
    _create_analysis_artifacts(batch_dir)

    # Create source file so reconciliation finds it
    _create_source_file(project_dir / "sources", prog_name)

    # 2. Create conversion_output_pointer.json
    _create_pointer_file(project_dir, conv_output_dir, project_id="test")

    # 3. Create conversion_report.json with compilation FAIL
    _create_conversion_report(conv_output_dir, prog_name, "FAIL", error_count=4)

    service = ConversionStatusService()

    # 4. Generate initial status, then enrich it
    initial_status = service.get_conversion_status("test", project_dir, save_to_disk=True)
    enriched_status = service.enrich_with_conversion_health_card(
        project_dir, conv_output_dir
    )

    # Sanity: enrichment worked
    assert "conversion_health_card" in enriched_status, (
        "Enrichment itself failed — test setup issue"
    )

    # 5. Expire the cache
    _expire_cache(project_dir)

    # 6. Call get_conversion_status() again (cache expired → regeneration)
    post_expiry_status = service.get_conversion_status(
        "test", project_dir, save_to_disk=True
    )

    # --- Assertions (expected behaviour — will FAIL on unfixed code) ---

    # A. conversion_health_card must still be present
    assert "conversion_health_card" in post_expiry_status, (
        "BUG CONFIRMED: 'conversion_health_card' key is missing after cache expiry. "
        f"Keys present: {list(post_expiry_status.keys())}"
    )

    # B. Per-file stages must include Gate D
    files = post_expiry_status.get("files", [])
    gate_d_found = any(
        stage.get("name") == "Compilation (Gate D)"
        for f in files
        for stage in f.get("stages", [])
    )
    assert gate_d_found, (
        "BUG CONFIRMED: No 'Compilation (Gate D)' stage found in any file after "
        "cache expiry. Stages present: "
        + str([s.get("name") for f in files for s in f.get("stages", [])])
    )

    # C. output_counts["partial"] must be > 0 for compilation-failed programs
    output_counts = post_expiry_status.get("output_counts", {})
    assert output_counts.get("partial", 0) > 0, (
        "BUG CONFIRMED: output_counts['partial'] is 0 after cache expiry despite "
        f"compilation failure. output_counts = {output_counts}"
    )


def test_enrichment_marks_success_row_partial_when_diagnostics_show_compile_errors(tmp_path):
    """
    If Gate D/Gate E diagnostics still contain compilation errors, the row
    status must not remain "success" even when compilation_status drifted to PASS.
    """
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    conv_output_dir = tmp_path / "conversion_output"
    prog_name = "DATEDAYS"

    batch_dir = project_dir / "analysis" / "analysis" / f"batch_{prog_name}"
    _create_analysis_artifacts(batch_dir)
    _create_source_file(project_dir / "sources", prog_name)
    _create_pointer_file(project_dir, conv_output_dir, project_id="test")

    # Simulate stale aggregated report: PASS with no structured errors.
    _create_conversion_report(conv_output_dir, prog_name, "PASS", error_count=0)

    # But Gate E / Maven output still contains real Java compile errors.
    _create_testing_report(
        conv_output_dir,
        "\n".join([
            "[ERROR] /workspace/DATEDAYS-module/src/main/java/com/company/util/service/DatedaysService.java:[65,29] cannot find symbol",
            "[ERROR]   symbol:   variable CobolFunction",
            "[ERROR]   location: class com.company.util.service.DatedaysService",
        ]),
        success=False,
    )

    service = ConversionStatusService()
    service.get_conversion_status("test", project_dir, save_to_disk=True)
    enriched = service.enrich_with_conversion_health_card(project_dir, conv_output_dir)

    file_entry = next(f for f in enriched["files"] if f["name"] == "DATEDAYS.cbl")
    assert file_entry["status"] == "partial"
    assert "Compilation:" in (file_entry.get("issue") or "")
    assert len((file_entry.get("diagnostics") or {}).get("compilation_errors") or []) > 0
