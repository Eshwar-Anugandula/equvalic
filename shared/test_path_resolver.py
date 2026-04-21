import os
from pathlib import Path

import pytest

from shared.path_resolver import PathResolver


class TestResolveArtifactsDir:
    def test_appends_analysis_to_project_dir(self):
        project = Path("/some/project")
        result = PathResolver.resolve_artifacts_dir(project)
        assert result.name == "analysis"
        assert str(result).endswith(os.sep.join(["some", "project", "analysis"]))

    def test_returns_absolute_path(self):
        result = PathResolver.resolve_artifacts_dir(Path("relative/project"))
        assert result.is_absolute()


class TestResolveWavePlanPath:
    def test_returns_wave_plan_json_inside_analysis(self):
        project = Path("/some/project")
        result = PathResolver.resolve_wave_plan_path(project)
        assert result.name == "wave_plan.json"
        assert "analysis" in result.parts

    def test_returns_absolute_path(self):
        result = PathResolver.resolve_wave_plan_path(Path("relative/project"))
        assert result.is_absolute()


class TestResolveProgramDir:
    def test_double_analysis_nesting(self):
        artifacts = Path("/output/myproject/analysis")
        result = PathResolver.resolve_program_dir(artifacts, "HELLO")
        # Should produce: .../analysis/analysis/batch_HELLO
        parts = result.parts
        assert "batch_HELLO" in parts
        # Verify double analysis nesting
        analysis_indices = [i for i, p in enumerate(parts) if p == "analysis"]
        assert len(analysis_indices) >= 2

    def test_batch_prefix(self):
        artifacts = Path("/output/proj/analysis")
        result = PathResolver.resolve_program_dir(artifacts, "COBPROG")
        assert result.name == "batch_COBPROG"

    def test_returns_absolute_path(self):
        result = PathResolver.resolve_program_dir(Path("rel/analysis"), "PGM")
        assert result.is_absolute()


class TestResolveUnifiedDir:
    def test_appends_unified(self):
        artifacts = Path("/output/proj/analysis")
        result = PathResolver.resolve_unified_dir(artifacts)
        assert result.name == "unified"

    def test_returns_absolute_path(self):
        result = PathResolver.resolve_unified_dir(Path("rel/analysis"))
        assert result.is_absolute()


class TestNormalize:
    def test_returns_absolute_path(self):
        result = PathResolver.normalize(Path("relative/path"))
        assert result.is_absolute()

    def test_handles_forward_slashes(self):
        result = PathResolver.normalize(Path("a/b/c"))
        assert result.is_absolute()
        assert result.name == "c"

    def test_handles_backslashes(self):
        # Backslashes in the string should be normalized
        result = PathResolver.normalize(Path("a\\b\\c"))
        assert result.is_absolute()

    def test_idempotent(self):
        path = Path("some/mixed\\path/here")
        first = PathResolver.normalize(path)
        second = PathResolver.normalize(first)
        assert first == second

    def test_resolves_dot_segments(self):
        result = PathResolver.normalize(Path("/a/b/../c"))
        assert "b" not in result.parts
        assert result.name == "c"


class TestValidateExists:
    def test_raises_on_missing_path(self):
        missing = Path("/nonexistent/path/to/artifact")
        with pytest.raises(FileNotFoundError, match="Expected artifact path does not exist"):
            PathResolver.validate_exists(missing)

    def test_error_message_includes_path(self):
        missing = Path("/nonexistent/artifact")
        with pytest.raises(FileNotFoundError) as exc_info:
            PathResolver.validate_exists(missing)
        assert "nonexistent" in str(exc_info.value)
        assert "artifact" in str(exc_info.value)

    def test_error_message_includes_expected_structure(self):
        missing = Path("/nonexistent/artifact")
        with pytest.raises(FileNotFoundError, match="analysis/batch_"):
            PathResolver.validate_exists(missing)

    def test_no_error_on_existing_path(self, tmp_path):
        existing_file = tmp_path / "test.json"
        existing_file.write_text("{}")
        # Should not raise
        PathResolver.validate_exists(existing_file)

    def test_no_error_on_existing_directory(self, tmp_path):
        # Should not raise for directories either
        PathResolver.validate_exists(tmp_path)
