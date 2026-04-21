"""
Preservation Property Tests — Analysis-Only Projects Unchanged After Fix

**Validates: Requirements 3.1, 3.2, 3.4, 3.5**

These tests confirm baseline behaviour that MUST be preserved by the bugfix.
They MUST PASS on unfixed code — failure would indicate a regression.

Property 2: For all project configurations where conversion_output_pointer.json
does NOT exist, the returned status:
  - Has no "conversion_health_card" key
  - Has output_counts derived solely from analysis artifact directories
  - Has file stages containing only analysis stages (no Gate A/B/C/D)
"""
import json
import os
import sys
import time
from pathlib import Path

import pytest
from hypothesis import given, settings, HealthCheck, assume
from hypothesis import strategies as st

# ---------------------------------------------------------------------------
# Path setup
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).parent.parent / "backend_engine_cbl_java"))

from services.conversion_status_service import ConversionStatusService

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ANALYSIS_ONLY_STAGES = frozenset({
    "Discovery",
    "Preprocess",
    "Parse",
    "IR Generation",
    "SQL Extraction",
    "Summarization",
    "Dependency",
    "Conversion",
    "Metadata Extraction",
})

GATE_STAGES = frozenset({
    "Code Generation (Gate A)",
    "Service Generation (Gate B)",
    "Type Consistency (Gate C)",
    "Compilation (Gate D)",
    "Semantic Equivalence",
})

# ---------------------------------------------------------------------------
# Hypothesis strategies
# ---------------------------------------------------------------------------
_program_name_st = st.from_regex(r"[A-Z]{3,8}[0-9]{0,2}", fullmatch=True)

_num_programs_st = st.integers(min_value=1, max_value=4)

# Which of the four artifact sub-dirs to create (at least one so batch_* is meaningful)
_artifact_subset_st = st.lists(
    st.sampled_from(["ast", "ir", "summary", "preprocessed"]),
    min_size=1,
    max_size=4,
    unique=True,
)


# ---------------------------------------------------------------------------
# Helpers (reused patterns from Task 1 test)
# ---------------------------------------------------------------------------

def _create_analysis_artifacts(batch_dir: Path, artifact_dirs=None) -> None:
    """Create analysis artifact sub-directories.

    If *artifact_dirs* is None, all four are created (full success).
    """
    if artifact_dirs is None:
        artifact_dirs = ["ast", "ir", "summary", "preprocessed"]
    for sub in artifact_dirs:
        d = batch_dir / sub
        d.mkdir(parents=True, exist_ok=True)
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
    """Create a COBOL source file so reconciliation logic finds it."""
    sources_dir.mkdir(parents=True, exist_ok=True)
    (sources_dir / f"{prog_name}.cbl").write_text(
        "IDENTIFICATION DIVISION.", encoding="utf-8"
    )


def _expire_cache(project_dir: Path) -> None:
    """Set conversion_status.json mtime to >5 minutes ago."""
    status_file = project_dir / "analysis" / "conversion_status.json"
    if status_file.is_file():
        old_time = time.time() - 400  # ~6 min 40 s ago
        os.utime(str(status_file), (old_time, old_time))


def _create_pointer_file(
    project_dir: Path, output_dir_value: str, project_id: str = "test"
) -> None:
    """Create conversion_output_pointer.json in the analysis directory."""
    pointer_path = project_dir / "analysis" / "conversion_output_pointer.json"
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    pointer_data = {
        "output_dir": output_dir_value,
        "project_id": project_id,
    }
    pointer_path.write_text(json.dumps(pointer_data), encoding="utf-8")


# ---------------------------------------------------------------------------
# Property 2: Analysis-Only Projects — No conversion_health_card, no gates
# ---------------------------------------------------------------------------

@settings(
    max_examples=10,
    deadline=30_000,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    prog_name=_program_name_st,
    artifact_dirs=_artifact_subset_st,
)
def test_analysis_only_project_no_health_card_no_gates(
    tmp_path_factory, prog_name: str, artifact_dirs
):
    """
    **Validates: Requirements 3.2, 3.4, 3.5**

    Property 2: Preservation — Analysis-Only Projects Unchanged

    For all project configurations where conversion_output_pointer.json does
    NOT exist:
      - "conversion_health_card" key MUST NOT be present
      - output_counts are derived solely from analysis artifact directories
      - File stages contain only analysis stages — no Gate A/B/C/D stages
    """
    tmp_path = tmp_path_factory.mktemp("pres")
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    # Create analysis artifacts (no pointer file → analysis-only)
    batch_dir = project_dir / "analysis" / "analysis" / f"batch_{prog_name}"
    _create_analysis_artifacts(batch_dir, artifact_dirs=artifact_dirs)

    # Create source file for reconciliation
    _create_source_file(project_dir / "sources", prog_name)

    # Ensure NO conversion_output_pointer.json exists
    pointer_path = project_dir / "analysis" / "conversion_output_pointer.json"
    assert not pointer_path.exists(), "Setup error: pointer file should not exist"

    service = ConversionStatusService()
    status = service.get_conversion_status("test", project_dir, save_to_disk=True)

    # A. conversion_health_card MUST NOT be present
    assert "conversion_health_card" not in status, (
        f"REGRESSION: 'conversion_health_card' found in analysis-only project. "
        f"Keys: {list(status.keys())}"
    )

    # B. File stages must contain only analysis stages (no gate stages)
    for f in status.get("files", []):
        for stage in f.get("stages", []):
            stage_name = stage.get("name", "")
            assert stage_name not in GATE_STAGES, (
                f"REGRESSION: Gate stage '{stage_name}' found in analysis-only "
                f"project for file '{f.get('name')}'"
            )

    # C. output_counts must be present and consistent
    output_counts = status.get("output_counts", {})
    total = output_counts.get("total", 0)
    assert total > 0, (
        f"output_counts.total should be > 0 for a project with source files. "
        f"Got: {output_counts}"
    )
    assert total == (
        output_counts.get("successful", 0)
        + output_counts.get("partial", 0)
        + output_counts.get("failed", 0)
    ), f"output_counts total mismatch: {output_counts}"


# ---------------------------------------------------------------------------
# Preservation: Within-TTL cache hit returns cached status as-is
# ---------------------------------------------------------------------------

def test_within_ttl_cache_hit_returns_cached(tmp_path):
    """
    **Validates: Requirements 3.1**

    Within-TTL cache hit: create a fresh conversion_status.json (<5 min old),
    verify it is returned as-is without regeneration.
    """
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    # Create a source file and analysis artifacts
    prog_name = "TESTPROG"
    batch_dir = project_dir / "analysis" / "analysis" / f"batch_{prog_name}"
    _create_analysis_artifacts(batch_dir)
    _create_source_file(project_dir / "sources", prog_name)

    service = ConversionStatusService()

    # Generate initial status (creates conversion_status.json)
    first_status = service.get_conversion_status("test", project_dir, save_to_disk=True)
    assert first_status.get("success") is True

    # Read the cached file to get its exact content
    status_file = project_dir / "analysis" / "conversion_status.json"
    assert status_file.is_file(), "Status file should have been saved to disk"
    cached_content = json.loads(status_file.read_text(encoding="utf-8"))

    # Call again — should return cached version (file is <5 min old)
    second_status = service.get_conversion_status("test", project_dir, save_to_disk=True)

    # The cached status should be returned as-is
    assert second_status == cached_content, (
        "Within-TTL call should return the cached status exactly as-is. "
        f"Diff keys: cached={set(cached_content.keys())}, "
        f"second={set(second_status.keys())}"
    )


# ---------------------------------------------------------------------------
# Preservation: First-time generation (no cached file)
# ---------------------------------------------------------------------------

def test_first_time_generation_from_analysis_artifacts(tmp_path):
    """
    **Validates: Requirements 3.4**

    First-time generation: no cached file exists, verify fresh generation
    from analysis artifacts.
    """
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    prog_name = "FRESHPROG"
    batch_dir = project_dir / "analysis" / "analysis" / f"batch_{prog_name}"
    _create_analysis_artifacts(batch_dir)
    _create_source_file(project_dir / "sources", prog_name)

    # Ensure no cached file exists
    status_file = project_dir / "analysis" / "conversion_status.json"
    assert not status_file.exists()

    service = ConversionStatusService()
    status = service.get_conversion_status("test", project_dir, save_to_disk=True)

    # Should succeed
    assert status.get("success") is True, f"Fresh generation failed: {status}"

    # Should have input_counts, output_counts, files
    assert "input_counts" in status
    assert "output_counts" in status
    assert "files" in status

    # Should NOT have conversion_health_card (analysis-only)
    assert "conversion_health_card" not in status

    # Files should have analysis stages only
    for f in status.get("files", []):
        for stage in f.get("stages", []):
            assert stage.get("name") not in GATE_STAGES, (
                f"Gate stage '{stage.get('name')}' in first-time generation"
            )

    # Status file should now exist on disk
    assert status_file.is_file(), "Status should have been saved to disk"


# ---------------------------------------------------------------------------
# Preservation: Pointer file with invalid/missing output_dir → graceful fallback
# ---------------------------------------------------------------------------

def test_pointer_file_invalid_output_dir_graceful_fallback(tmp_path):
    """
    **Validates: Requirements 3.5**

    Pointer file exists but output_dir path is invalid/missing → graceful
    fallback to base status (no crash).

    NOTE: On unfixed code, get_conversion_status() does NOT read the pointer
    file at all, so this test trivially passes. After the fix, the code will
    read the pointer but must handle an invalid path gracefully.
    """
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    prog_name = "FALLBACK"
    batch_dir = project_dir / "analysis" / "analysis" / f"batch_{prog_name}"
    _create_analysis_artifacts(batch_dir)
    _create_source_file(project_dir / "sources", prog_name)

    # Create pointer file pointing to a non-existent directory
    nonexistent_dir = tmp_path / "does_not_exist" / "conversion_output"
    _create_pointer_file(project_dir, str(nonexistent_dir), project_id="test")

    service = ConversionStatusService()

    # Should NOT crash — must return a valid status dict
    status = service.get_conversion_status("test", project_dir, save_to_disk=True)

    assert isinstance(status, dict), f"Expected dict, got {type(status)}"
    assert status.get("success") is True, (
        f"Status should succeed even with invalid pointer. Got: {status}"
    )

    # Should still have basic structure
    assert "input_counts" in status
    assert "output_counts" in status
    assert "files" in status


# ---------------------------------------------------------------------------
# Preservation: Pointer file with invalid JSON → graceful fallback
# ---------------------------------------------------------------------------

def test_pointer_file_invalid_json_graceful_fallback(tmp_path):
    """
    **Validates: Requirements 3.5**

    Pointer file exists but contains invalid JSON → graceful fallback to
    base status (no crash).

    NOTE: On unfixed code, get_conversion_status() does NOT read the pointer
    file at all, so this test trivially passes. After the fix, the code will
    attempt to parse the pointer and must handle invalid JSON gracefully.
    """
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    prog_name = "BADJSON"
    batch_dir = project_dir / "analysis" / "analysis" / f"batch_{prog_name}"
    _create_analysis_artifacts(batch_dir)
    _create_source_file(project_dir / "sources", prog_name)

    # Create pointer file with invalid JSON
    pointer_path = project_dir / "analysis" / "conversion_output_pointer.json"
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    pointer_path.write_text("{ this is not valid json !!!", encoding="utf-8")

    service = ConversionStatusService()

    # Should NOT crash — must return a valid status dict
    status = service.get_conversion_status("test", project_dir, save_to_disk=True)

    assert isinstance(status, dict), f"Expected dict, got {type(status)}"
    assert status.get("success") is True, (
        f"Status should succeed even with bad pointer JSON. Got: {status}"
    )

    # Should still have basic structure
    assert "input_counts" in status
    assert "output_counts" in status
    assert "files" in status
