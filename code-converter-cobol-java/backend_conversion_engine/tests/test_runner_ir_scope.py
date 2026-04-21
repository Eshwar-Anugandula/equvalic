"""Scoped run_conversion must not fall back to full-repo generation on IR miss."""

from unittest.mock import MagicMock, patch

import pytest

from core.runner import IrProgramNotFoundError, run_conversion


def test_run_conversion_raises_when_program_missing_from_ir():
    with patch("core.runner.ConversionEngine") as MockEngine:
        mock_inst = MagicMock()
        mock_inst.ir_files = {"ORDINV": {"stub": True}}
        mock_inst.loader.load_ir_files.return_value = {"ORDINV": {}}
        mock_inst.get_generation_summary.return_value = {"files_written": 3}
        MockEngine.return_value = mock_inst

        with pytest.raises(IrProgramNotFoundError) as exc_info:
            run_conversion(
                "/tmp/artifacts",
                "/tmp/out",
                program_name="EXECUTE",
                consolidated_architecture={"modules": []},
            )

        assert "EXECUTE" in str(exc_info.value)
        assert "ORDINV" in str(exc_info.value)
        mock_inst.generate_all.assert_not_called()


def test_run_conversion_calls_generate_all_when_program_matches_ir():
    with patch("core.runner.ConversionEngine") as MockEngine:
        mock_inst = MagicMock()
        mock_inst.ir_files = {"Ordinv": {"stub": True}}
        mock_inst.loader.load_ir_files.return_value = {"Ordinv": {}}
        mock_inst.get_generation_summary.return_value = {"files_written": 5}
        MockEngine.return_value = mock_inst

        summary = run_conversion(
            "/tmp/artifacts",
            "/tmp/out",
            program_name="ORDINV",
            consolidated_architecture={"modules": []},
        )

        assert summary["files_written"] == 5
        mock_inst.generate_all.assert_called_once()


def test_run_conversion_full_manifest_when_program_name_none():
    with patch("core.runner.ConversionEngine") as MockEngine:
        mock_inst = MagicMock()
        mock_inst.ir_files = {"A": {}, "B": {}}
        mock_inst.loader.load_ir_files.return_value = {"A": {}, "B": {}}
        mock_inst.get_generation_summary.return_value = {"files_written": 10}
        MockEngine.return_value = mock_inst

        summary = run_conversion("/tmp/artifacts", "/tmp/out", program_name=None)

        mock_inst.generate_all.assert_called_once()
        assert summary["files_written"] == 10


def test_run_conversion_dry_run_scaffold_skips_generate_all():
    with patch("core.runner.ConversionEngine") as MockEngine:
        mock_inst = MagicMock()
        mock_inst.ir_files = {"A": {}}
        mock_inst.loader.load_ir_files.return_value = {"A": {}}
        mock_inst.run_java_scaffold_dry_run.return_value = {
            "dry_run_scaffold": True,
            "files_written": 1,
        }
        MockEngine.return_value = mock_inst

        summary = run_conversion("/tmp/artifacts", "/tmp/out", dry_run_scaffold=True)

        mock_inst.generate_all.assert_not_called()
        mock_inst.run_java_scaffold_dry_run.assert_called_once()
        assert summary.get("dry_run_scaffold") is True
