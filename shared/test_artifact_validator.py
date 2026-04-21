"""Unit tests for shared/artifact_validator.py"""
import json
import logging
from pathlib import Path

import pytest

from shared.artifact_validator import (
    ArtifactValidator,
    ValidationError,
    SCHEMA_MAP,
)

SCHEMAS_DIR = Path(__file__).parent / "schemas"


class TestValidationErrorDataclass:
    def test_fields(self):
        err = ValidationError(
            file_path="/tmp/test.json",
            schema_type="wave_plan",
            message="missing field",
            json_path="$.waves",
        )
        assert err.file_path == "/tmp/test.json"
        assert err.schema_type == "wave_plan"
        assert err.message == "missing field"
        assert err.json_path == "$.waves"


class TestSchemaMap:
    def test_all_six_entries(self):
        expected = {
            "wave_plan", "enriched_manifest", "unified_architecture",
            "ir", "program_summary", "platform_config",
        }
        assert set(SCHEMA_MAP.keys()) == expected

    def test_all_schema_files_exist(self):
        for schema_type, filename in SCHEMA_MAP.items():
            assert (SCHEMAS_DIR / filename).exists(), f"Missing schema: {filename}"


class TestArtifactValidatorInit:
    def test_creates_with_schemas_dir(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v._schemas_dir == SCHEMAS_DIR
        assert v._schema_cache == {}

    def test_schema_cache_populated_on_first_load(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        schema = v._load_schema("wave_plan")
        assert "wave_plan" in v._schema_cache
        assert schema["title"] == "WavePlan"

    def test_schema_cache_reused(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        s1 = v._load_schema("ir")
        s2 = v._load_schema("ir")
        assert s1 is s2  # same object from cache


class TestValidate:
    def test_valid_wave_plan(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        artifact = {
            "project_id": "test_proj",
            "created_at": "2024-01-01T00:00:00Z",
            "waves": [
                {
                    "wave_id": "wave_1",
                    "programs": [
                        {"program_name": "PROG1", "status": "PENDING"}
                    ],
                }
            ],
        }
        errors = v.validate(artifact, "wave_plan")
        assert errors == []

    def test_invalid_wave_plan_missing_required(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        artifact = {"project_id": "test"}  # missing created_at and waves
        errors = v.validate(artifact, "wave_plan", "/tmp/bad.json")
        assert len(errors) >= 1
        assert all(e.schema_type == "wave_plan" for e in errors)
        assert all(e.file_path == "/tmp/bad.json" for e in errors)

    def test_invalid_ir_missing_fields(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        artifact = {"program_id": "P1"}  # missing program_name, data_division, procedure_division
        errors = v.validate(artifact, "ir")
        assert len(errors) >= 1
        msg_texts = [e.message for e in errors]
        assert any("program_name" in m for m in msg_texts)

    def test_valid_enriched_manifest(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        artifact = {
            "classes": [{"name": "HelloService", "type": "service"}],
            "programs": [{"name": "HELLO", "entry_point": True}],
        }
        errors = v.validate(artifact, "enriched_manifest")
        assert errors == []

    def test_json_path_populated(self):
        v = ArtifactValidator(SCHEMAS_DIR)
        artifact = {
            "project_id": "proj1",
            "created_at": "2024-01-01T00:00:00Z",
            "waves": [
                {
                    "wave_id": "wave_1",
                    "programs": [
                        {"program_name": "P1", "status": "INVALID_STATUS"}
                    ],
                }
            ],
        }
        errors = v.validate(artifact, "wave_plan")
        assert len(errors) >= 1
        assert errors[0].json_path.startswith("$.")


class TestValidateFile:
    def test_valid_file(self, tmp_path):
        v = ArtifactValidator(SCHEMAS_DIR)
        f = tmp_path / "ir.json"
        f.write_text(json.dumps({
            "program_id": "P1",
            "program_name": "HELLO",
            "data_division": {},
            "procedure_division": {},
        }))
        errors = v.validate_file(f, "ir")
        assert errors == []

    def test_invalid_file(self, tmp_path):
        v = ArtifactValidator(SCHEMAS_DIR)
        f = tmp_path / "bad_ir.json"
        f.write_text(json.dumps({"program_id": "P1"}))
        errors = v.validate_file(f, "ir")
        assert len(errors) >= 1
        assert str(f) in errors[0].file_path


class TestValidateProjectArtifacts:
    def _setup_project(self, tmp_path):
        """Create a minimal valid project artifact structure."""
        artifacts_dir = tmp_path / "analysis"
        unified_dir = artifacts_dir / "unified"
        unified_dir.mkdir(parents=True)

        # wave_plan.json at artifacts_dir level
        (artifacts_dir / "wave_plan.json").write_text(json.dumps({
            "project_id": "test",
            "created_at": "2024-01-01T00:00:00Z",
            "waves": [{"wave_id": "wave_1", "programs": [{"program_name": "P1", "status": "PENDING"}]}],
        }))
        # enriched_manifest.json in unified/
        (unified_dir / "enriched_manifest.json").write_text(json.dumps({
            "classes": [{"name": "P1Service", "type": "service"}],
            "programs": [{"name": "P1"}],
        }))
        # unified_architecture.json in unified/
        (unified_dir / "unified_architecture.json").write_text(json.dumps({
            "project_id": "test",
        }))

        return artifacts_dir

    def test_all_valid(self, tmp_path):
        artifacts_dir = self._setup_project(tmp_path)
        v = ArtifactValidator(SCHEMAS_DIR)
        errors = v.validate_project_artifacts(artifacts_dir)
        assert errors == []

    def test_missing_wave_plan(self, tmp_path):
        artifacts_dir = self._setup_project(tmp_path)
        (artifacts_dir / "wave_plan.json").unlink()
        v = ArtifactValidator(SCHEMAS_DIR)
        errors = v.validate_project_artifacts(artifacts_dir)
        assert any("wave_plan.json" in e.message for e in errors)

    def test_missing_enriched_manifest(self, tmp_path):
        artifacts_dir = self._setup_project(tmp_path)
        (artifacts_dir / "unified" / "enriched_manifest.json").unlink()
        v = ArtifactValidator(SCHEMAS_DIR)
        errors = v.validate_project_artifacts(artifacts_dir)
        assert any("enriched_manifest.json" in e.message for e in errors)

    def test_validates_per_program_ir(self, tmp_path):
        artifacts_dir = self._setup_project(tmp_path)
        # Add a batch dir with valid IR
        batch_dir = artifacts_dir / "analysis" / "batch_HELLO"
        ir_dir = batch_dir / "ir"
        ir_dir.mkdir(parents=True)
        (ir_dir / "IR.json").write_text(json.dumps({
            "program_id": "HELLO",
            "program_name": "HELLO",
            "data_division": {},
            "procedure_division": {},
        }))
        v = ArtifactValidator(SCHEMAS_DIR)
        errors = v.validate_project_artifacts(artifacts_dir)
        assert errors == []

    def test_invalid_ir_reported(self, tmp_path):
        artifacts_dir = self._setup_project(tmp_path)
        batch_dir = artifacts_dir / "analysis" / "batch_BAD"
        ir_dir = batch_dir / "ir"
        ir_dir.mkdir(parents=True)
        (ir_dir / "IR.json").write_text(json.dumps({"program_id": "BAD"}))
        v = ArtifactValidator(SCHEMAS_DIR)
        errors = v.validate_project_artifacts(artifacts_dir)
        ir_errors = [e for e in errors if e.schema_type == "ir"]
        assert len(ir_errors) >= 1

    def test_warns_missing_source_files(self, tmp_path, caplog):
        artifacts_dir = self._setup_project(tmp_path)
        batch_dir = artifacts_dir / "analysis" / "batch_NOSRC"
        batch_dir.mkdir(parents=True)
        v = ArtifactValidator(SCHEMAS_DIR)
        with caplog.at_level(logging.WARNING):
            v.validate_project_artifacts(artifacts_dir)
        assert any("No COBOL source file" in r.message for r in caplog.records)


class TestCheckSourceFiles:
    def test_returns_true_with_cbl(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "HELLO.cbl").write_text("IDENTIFICATION DIVISION.")
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v.check_source_files(tmp_path) is True

    def test_returns_true_with_cob(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "HELLO.cob").write_text("IDENTIFICATION DIVISION.")
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v.check_source_files(tmp_path) is True

    def test_returns_true_with_cobol(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "HELLO.cobol").write_text("IDENTIFICATION DIVISION.")
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v.check_source_files(tmp_path) is True

    def test_returns_false_no_source_dir(self, tmp_path):
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v.check_source_files(tmp_path) is False

    def test_returns_false_empty_source_dir(self, tmp_path):
        (tmp_path / "source").mkdir()
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v.check_source_files(tmp_path) is False

    def test_returns_false_wrong_extension(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "HELLO.java").write_text("class Hello {}")
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v.check_source_files(tmp_path) is False

    def test_case_insensitive_extension(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "HELLO.CBL").write_text("IDENTIFICATION DIVISION.")
        v = ArtifactValidator(SCHEMAS_DIR)
        assert v.check_source_files(tmp_path) is True


class TestCopySourceAtomic:
    def test_copies_file_to_source_dir(self, tmp_path):
        src = tmp_path / "original" / "HELLO.cbl"
        src.parent.mkdir()
        src.write_text("IDENTIFICATION DIVISION.")
        program_dir = tmp_path / "batch_HELLO"
        program_dir.mkdir()

        v = ArtifactValidator(SCHEMAS_DIR)
        v.copy_source_atomic(src, program_dir)

        dest = program_dir / "source" / "HELLO.cbl"
        assert dest.exists()
        assert dest.read_text() == "IDENTIFICATION DIVISION."

    def test_tmp_dir_cleaned_after_success(self, tmp_path):
        src = tmp_path / "original" / "HELLO.cbl"
        src.parent.mkdir()
        src.write_text("IDENTIFICATION DIVISION.")
        program_dir = tmp_path / "batch_HELLO"
        program_dir.mkdir()

        v = ArtifactValidator(SCHEMAS_DIR)
        v.copy_source_atomic(src, program_dir)

        tmp_dir = program_dir / "source" / ".tmp"
        # .tmp dir may exist but should be empty (file was renamed out)
        if tmp_dir.exists():
            assert list(tmp_dir.iterdir()) == []

    def test_raises_on_nonexistent_source(self, tmp_path):
        src = tmp_path / "nonexistent.cbl"
        program_dir = tmp_path / "batch_X"
        program_dir.mkdir()

        v = ArtifactValidator(SCHEMAS_DIR)
        with pytest.raises(RuntimeError, match="SOURCE_COPY_FAILED"):
            v.copy_source_atomic(src, program_dir)
