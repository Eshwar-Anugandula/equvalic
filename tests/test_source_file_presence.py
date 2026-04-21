"""
Property test P4: Source file presence check.

Generates random program directories with/without COBOL source files.
Verifies check_source_files returns True only when .cbl/.cob/.cobol exists.

Validates: Req 2.6, F-05
"""

import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from shared.artifact_validator import ArtifactValidator

SCHEMAS_DIR = Path("shared/schemas")


_cobol_ext = st.sampled_from([".cbl", ".cob", ".cobol"])
_non_cobol_ext = st.sampled_from([".txt", ".java", ".py", ".json", ".xml"])
_filename = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
    min_size=1, max_size=8,
)


class TestSourceFilePresenceCheck:

    @given(name=_filename, ext=_cobol_ext)
    @settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_returns_true_with_cobol_source(self, name, ext):
        v = ArtifactValidator(SCHEMAS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            prog_dir = Path(tmp)
            source_dir = prog_dir / "source"
            source_dir.mkdir()
            (source_dir / f"{name}{ext}").write_text("IDENTIFICATION DIVISION.")
            assert v.check_source_files(prog_dir) is True

    @given(name=_filename, ext=_non_cobol_ext)
    @settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_returns_false_without_cobol_source(self, name, ext):
        v = ArtifactValidator(SCHEMAS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            prog_dir = Path(tmp)
            source_dir = prog_dir / "source"
            source_dir.mkdir()
            (source_dir / f"{name}{ext}").write_text("not cobol")
            assert v.check_source_files(prog_dir) is False

    def test_returns_false_no_source_dir(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            assert v.check_source_files(Path(tmp)) is False

    def test_returns_false_empty_source_dir(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "source").mkdir()
            assert v.check_source_files(Path(tmp)) is False

    @given(
        cobol_name=_filename,
        cobol_ext=_cobol_ext,
        other_name=_filename,
        other_ext=_non_cobol_ext,
    )
    @settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    def test_returns_true_with_mixed_files(self, cobol_name, cobol_ext, other_name, other_ext):
        v = ArtifactValidator(SCHEMAS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            prog_dir = Path(tmp)
            source_dir = prog_dir / "source"
            source_dir.mkdir()
            (source_dir / f"{cobol_name}{cobol_ext}").write_text("COBOL")
            (source_dir / f"{other_name}{other_ext}").write_text("other")
            assert v.check_source_files(prog_dir) is True

    def test_copy_source_atomic(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            prog_dir = Path(tmp) / "batch_TEST"
            prog_dir.mkdir()
            src_file = Path(tmp) / "TEST.cbl"
            src_file.write_text("IDENTIFICATION DIVISION.")
            v.copy_source_atomic(src_file, prog_dir)
            assert (prog_dir / "source" / "TEST.cbl").exists()
            assert v.check_source_files(prog_dir) is True
