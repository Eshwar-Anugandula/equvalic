"""
Unit tests for ManifestLoader validation enhancements (Task 2.3).

Validates:
- ArtifactValidator is initialized in __init__
- _load_and_validate loads JSON and validates against schema
- load_enriched_manifest uses _load_and_validate
- load_unified_architecture uses _load_and_validate
- load_ir_files catches ValueError and marks program FAILED
- load_ir_files calls check_source_files and logs WARNING if missing
"""

import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Ensure the conversion engine root is on sys.path for imports
CE_ROOT = str(Path(__file__).resolve().parent.parent / "code-converter-cobol-java" / "backend_conversion_engine")
if CE_ROOT not in sys.path:
    sys.path.insert(0, CE_ROOT)


@pytest.fixture
def artifacts_dir(tmp_path):
    """Create a minimal artifacts directory structure."""
    unified = tmp_path / "unified"
    unified.mkdir()

    # enriched_manifest.json
    manifest = {"project_id": "test_proj", "programs": [{"program_name": "HELLO"}]}
    (unified / "enriched_manifest.json").write_text(json.dumps(manifest))

    # unified_architecture.json
    arch = {"project_id": "test_proj", "architecture": {}}
    (unified / "unified_architecture.json").write_text(json.dumps(arch))

    # IR file in batch directory
    batch_dir = tmp_path / "analysis" / "batch_HELLO"
    ir_dir = batch_dir / "ir"
    ir_dir.mkdir(parents=True)
    ir_data = {
        "program_id": "HELLO",
        "program_name": "HELLO",
        "data_division": {},
        "procedure_division": {},
    }
    (ir_dir / "IR.json").write_text(json.dumps(ir_data))

    return tmp_path


@pytest.fixture
def mock_validator():
    """Create a mock ArtifactValidator that passes all validations."""
    validator = MagicMock()
    validator.validate.return_value = []  # no errors
    validator.check_source_files.return_value = True
    return validator


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_init_creates_validator(mock_ir_dedup, mock_av_cls, mock_pc_cls, tmp_path):
    """ArtifactValidator is created in __init__ with schemas_dir from config."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    from core.manifest_loader import ManifestLoader

    loader = ManifestLoader(str(tmp_path))

    mock_pc_cls.load.assert_called_once()
    mock_av_cls.assert_called_once_with(Path("shared/schemas"))
    assert loader._validator is mock_av_cls.return_value


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_load_and_validate_success(mock_ir_dedup, mock_av_cls, mock_pc_cls, tmp_path):
    """_load_and_validate returns parsed data when validation passes."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    mock_validator = MagicMock()
    mock_validator.validate.return_value = []
    mock_av_cls.return_value = mock_validator

    from core.manifest_loader import ManifestLoader

    test_data = {"key": "value"}
    test_file = tmp_path / "test.json"
    test_file.write_text(json.dumps(test_data))

    loader = ManifestLoader(str(tmp_path))
    result = loader._load_and_validate(test_file, "ir")

    assert result == test_data
    mock_validator.validate.assert_called_once_with(test_data, "ir", str(test_file))


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_load_and_validate_raises_on_errors(mock_ir_dedup, mock_av_cls, mock_pc_cls, tmp_path):
    """_load_and_validate raises ValueError when validation fails."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    from shared.artifact_validator import ValidationError

    mock_validator = MagicMock()
    mock_validator.validate.return_value = [
        ValidationError(
            file_path="test.json",
            schema_type="ir",
            message="missing required field",
            json_path="$.program_id",
        )
    ]
    mock_av_cls.return_value = mock_validator

    from core.manifest_loader import ManifestLoader

    test_file = tmp_path / "bad.json"
    test_file.write_text(json.dumps({"incomplete": True}))

    loader = ManifestLoader(str(tmp_path))
    with pytest.raises(ValueError, match="Artifact validation failed"):
        loader._load_and_validate(test_file, "ir")


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_load_enriched_manifest_uses_validate(mock_ir_dedup, mock_av_cls, mock_pc_cls, artifacts_dir):
    """load_enriched_manifest delegates to _load_and_validate."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    mock_validator = MagicMock()
    mock_validator.validate.return_value = []
    mock_av_cls.return_value = mock_validator

    from core.manifest_loader import ManifestLoader

    loader = ManifestLoader(str(artifacts_dir))
    result = loader.load_enriched_manifest()

    assert result["project_id"] == "test_proj"
    mock_validator.validate.assert_called_once()
    call_args = mock_validator.validate.call_args
    assert call_args[0][1] == "enriched_manifest"


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_load_unified_architecture_uses_validate(mock_ir_dedup, mock_av_cls, mock_pc_cls, artifacts_dir):
    """load_unified_architecture delegates to _load_and_validate."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    mock_validator = MagicMock()
    mock_validator.validate.return_value = []
    mock_av_cls.return_value = mock_validator

    from core.manifest_loader import ManifestLoader

    loader = ManifestLoader(str(artifacts_dir))
    result = loader.load_unified_architecture()

    assert result["project_id"] == "test_proj"
    mock_validator.validate.assert_called_once()
    call_args = mock_validator.validate.call_args
    assert call_args[0][1] == "unified_architecture"


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_load_ir_files_marks_failed_on_validation_error(
    mock_ir_dedup, mock_av_cls, mock_pc_cls, artifacts_dir, caplog
):
    """load_ir_files catches ValueError and logs FAILED for invalid IR."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    from shared.artifact_validator import ValidationError

    mock_validator = MagicMock()
    mock_validator.validate.return_value = [
        ValidationError(
            file_path="IR.json",
            schema_type="ir",
            message="missing program_id",
            json_path="$.program_id",
        )
    ]
    mock_validator.check_source_files.return_value = True
    mock_av_cls.return_value = mock_validator

    from core.manifest_loader import ManifestLoader

    loader = ManifestLoader(str(artifacts_dir))

    with caplog.at_level(logging.ERROR):
        result = loader.load_ir_files()

    # Program should be excluded from results (marked FAILED)
    assert "HELLO" not in result
    assert any("HELLO" in r.message and "FAILED" in r.message for r in caplog.records)


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_load_ir_files_warns_missing_source(
    mock_ir_dedup, mock_av_cls, mock_pc_cls, artifacts_dir, caplog
):
    """load_ir_files logs WARNING when COBOL source files are missing."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    mock_validator = MagicMock()
    mock_validator.validate.return_value = []
    mock_validator.check_source_files.return_value = False  # no source files
    mock_av_cls.return_value = mock_validator

    mock_ir_dedup.return_value.deduplicate_ir_data.side_effect = lambda d, **kw: d

    from core.manifest_loader import ManifestLoader

    loader = ManifestLoader(str(artifacts_dir))

    with caplog.at_level(logging.WARNING):
        result = loader.load_ir_files()

    # IR should still be loaded successfully
    assert "HELLO" in result
    assert any("No COBOL source file" in r.message for r in caplog.records)


@patch("core.manifest_loader.PlatformConfig")
@patch("core.manifest_loader.ArtifactValidator")
@patch("core.manifest_loader.IRDeduplicationService")
def test_load_ir_files_success_with_source(
    mock_ir_dedup, mock_av_cls, mock_pc_cls, artifacts_dir
):
    """load_ir_files succeeds when validation passes and source files exist."""
    mock_cfg = MagicMock()
    mock_cfg.get.return_value = "shared/schemas"
    mock_pc_cls.load.return_value = mock_cfg

    mock_validator = MagicMock()
    mock_validator.validate.return_value = []
    mock_validator.check_source_files.return_value = True
    mock_av_cls.return_value = mock_validator

    mock_ir_dedup.return_value.deduplicate_ir_data.side_effect = lambda d, **kw: d

    from core.manifest_loader import ManifestLoader

    loader = ManifestLoader(str(artifacts_dir))
    result = loader.load_ir_files()

    assert "HELLO" in result
    assert result["HELLO"]["program_name"] == "HELLO"
