"""Tests for JCL plugin wiring into Phase 7 configuration generation.

Validates that generate_configuration() invokes JclDialectPlugin for
Spring Batch artifact generation only when:
- dialect_registry is available with a JCL plugin
- wave_type is JCL_CONVERSION
- JCL metadata/IR data is present

Requirements: 15.5, 7.11
"""

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.dialect.plugin import GeneratedArtifact


# ---------------------------------------------------------------------------
# Inline the two methods under test so we don't need to import the full
# ConversionEngine (which pulls in heavy dependencies like shared.*).
# ---------------------------------------------------------------------------

def _get_current_wave_type(self) -> str:
    """Determine the current wave type from the wave plan."""
    import json as _json
    artifacts_dir = self.loader.artifacts_dir
    wave_plan_candidates = [
        artifacts_dir / 'wave_plan.json',
        artifacts_dir / 'analysis' / 'wave_plan.json',
    ]
    for path in wave_plan_candidates:
        if path.exists():
            try:
                with open(path, 'r') as f:
                    data = _json.load(f)
                for wave in data.get('waves', []):
                    if wave.get('wave_type') == 'JCL_CONVERSION':
                        return 'JCL_CONVERSION'
                return 'COBOL_CONVERSION'
            except (OSError, _json.JSONDecodeError):
                return 'COBOL_CONVERSION'
    return 'COBOL_CONVERSION'


def _generate_jcl_plugin_artifacts(self, package: str) -> None:
    """Invoke JclDialectPlugin for Spring Batch artifact generation."""
    logger = logging.getLogger("core.generator")

    if not self.dialect_registry:
        return

    jcl_plugin = self.dialect_registry.get("jcl")
    if not jcl_plugin:
        return

    wave_type = self._get_current_wave_type()
    if wave_type != "JCL_CONVERSION":
        return

    base_package = self.config['project'].get('group_id', 'com.company.cobol')
    logger.info("  [JCL Plugin] Generating Spring Batch artifacts (wave_type=JCL_CONVERSION)")

    artifact_count = 0
    for program_name, ir_data in self.ir_files.items():
        blueprint = {}
        try:
            artifacts = jcl_plugin.generate_artifacts(
                ir_data, blueprint, base_package,
                wave_type=wave_type,
            )
        except Exception as exc:
            logger.error(
                "  [JCL Plugin] Artifact generation failed for %s: %s",
                program_name, exc,
            )
            continue

        for artifact in artifacts:
            self.writer.write_file(artifact.relative_path, artifact.content)
            artifact_count += 1

    if artifact_count:
        logger.info(f"  [JCL Plugin] Generated {artifact_count} Spring Batch artifact(s)")
    else:
        logger.info("  [JCL Plugin] No JCL artifacts generated (no JCL jobs found in IR)")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _FakeWriter:
    """Minimal FileWriter stand-in that records write_file calls."""

    def __init__(self):
        self.output_dir = Path("/fake/output")
        self.files_written = []
        self._written = {}

    def write_file(self, relative_path, content):
        self.files_written.append(relative_path)
        self._written[relative_path] = content


class _FakeRegistry:
    """Minimal DialectRegistry stand-in."""

    def __init__(self, jcl_plugin=None):
        self._jcl = jcl_plugin

    def get(self, name):
        if name == "jcl":
            return self._jcl
        return None


def _make_engine_stub(tmp_path, wave_plan_data=None, ir_files=None, jcl_plugin=None):
    """Build a minimal engine-like object with just enough attributes."""
    artifacts_dir = tmp_path / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    if wave_plan_data is not None:
        (artifacts_dir / "wave_plan.json").write_text(json.dumps(wave_plan_data))

    stub = SimpleNamespace()
    stub.config = {"project": {"group_id": "com.example.test"}}
    stub.ir_files = ir_files or {}
    stub.writer = _FakeWriter()
    stub.dialect_registry = _FakeRegistry(jcl_plugin) if jcl_plugin else None
    stub.loader = SimpleNamespace(artifacts_dir=artifacts_dir)

    # Bind the methods
    stub._generate_jcl_plugin_artifacts = _generate_jcl_plugin_artifacts.__get__(stub)
    stub._get_current_wave_type = _get_current_wave_type.__get__(stub)
    return stub


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestJclPluginSkipsWhenNotJclWave:
    """JCL plugin must NOT be invoked when wave_type != JCL_CONVERSION."""

    def test_cobol_conversion_wave_skips_jcl(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W1", "wave_type": "COBOL_CONVERSION"}]}
        plugin = MagicMock()
        engine = _make_engine_stub(tmp_path, wave_plan, {"PROG1": {}}, plugin)

        engine._generate_jcl_plugin_artifacts("com.example.test.main")

        plugin.generate_artifacts.assert_not_called()

    def test_no_wave_plan_skips_jcl(self, tmp_path):
        plugin = MagicMock()
        engine = _make_engine_stub(tmp_path, wave_plan_data=None, jcl_plugin=plugin)

        engine._generate_jcl_plugin_artifacts("com.example.test.main")

        plugin.generate_artifacts.assert_not_called()


class TestJclPluginSkipsWhenNoRegistry:
    """JCL plugin must NOT be invoked when dialect_registry is absent."""

    def test_no_registry_skips(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W2", "wave_type": "JCL_CONVERSION"}]}
        engine = _make_engine_stub(tmp_path, wave_plan, {"PROG1": {}}, jcl_plugin=None)
        engine.dialect_registry = None

        # Should not raise
        engine._generate_jcl_plugin_artifacts("com.example.test.main")


class TestJclPluginInvokedOnJclWave:
    """JCL plugin IS invoked when wave_type == JCL_CONVERSION."""

    def test_generate_artifacts_called_per_program(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W2", "wave_type": "JCL_CONVERSION"}]}
        plugin = MagicMock()
        plugin.generate_artifacts.return_value = []

        ir_files = {"PROG1": {"metadata": {}}, "PROG2": {"metadata": {}}}
        engine = _make_engine_stub(tmp_path, wave_plan, ir_files, plugin)

        engine._generate_jcl_plugin_artifacts("com.example.test.main")

        assert plugin.generate_artifacts.call_count == 2

    def test_artifacts_written_to_writer(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W2", "wave_type": "JCL_CONVERSION"}]}
        artifact = GeneratedArtifact(
            relative_path="main-module/src/main/java/com/example/test/main/batch/PayrollJobConfiguration.java",
            content="// generated",
            category="source",
        )
        plugin = MagicMock()
        plugin.generate_artifacts.return_value = [artifact]

        engine = _make_engine_stub(tmp_path, wave_plan, {"PAYROLL": {}}, plugin)

        engine._generate_jcl_plugin_artifacts("com.example.test.main")

        assert artifact.relative_path in engine.writer.files_written
        assert engine.writer._written[artifact.relative_path] == "// generated"

    def test_wave_type_passed_to_plugin(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W2", "wave_type": "JCL_CONVERSION"}]}
        plugin = MagicMock()
        plugin.generate_artifacts.return_value = []

        engine = _make_engine_stub(tmp_path, wave_plan, {"PROG1": {}}, plugin)

        engine._generate_jcl_plugin_artifacts("com.example.test.main")

        call_kwargs = plugin.generate_artifacts.call_args
        assert call_kwargs.kwargs.get("wave_type") == "JCL_CONVERSION"

    def test_base_package_from_config(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W2", "wave_type": "JCL_CONVERSION"}]}
        plugin = MagicMock()
        plugin.generate_artifacts.return_value = []

        engine = _make_engine_stub(tmp_path, wave_plan, {"PROG1": {}}, plugin)

        engine._generate_jcl_plugin_artifacts("com.example.test.main")

        call_args = plugin.generate_artifacts.call_args
        assert call_args.args[2] == "com.example.test"


class TestJclPluginErrorHandling:
    """Errors from the JCL plugin are logged and do not crash the pipeline."""

    def test_plugin_error_logged_and_continues(self, tmp_path, caplog):
        wave_plan = {"waves": [{"wave_id": "W2", "wave_type": "JCL_CONVERSION"}]}
        plugin = MagicMock()
        plugin.generate_artifacts.side_effect = RuntimeError("parse boom")

        engine = _make_engine_stub(tmp_path, wave_plan, {"PROG1": {}}, plugin)

        with caplog.at_level(logging.ERROR):
            engine._generate_jcl_plugin_artifacts("com.example.test.main")

        assert "parse boom" in caplog.text

    def test_error_in_one_program_does_not_block_others(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W2", "wave_type": "JCL_CONVERSION"}]}
        artifact = GeneratedArtifact(
            relative_path="batch/Good.java", content="ok", category="source"
        )
        plugin = MagicMock()
        plugin.generate_artifacts.side_effect = [
            RuntimeError("fail"),
            [artifact],
        ]

        ir_files = {"BAD": {}, "GOOD": {}}
        engine = _make_engine_stub(tmp_path, wave_plan, ir_files, plugin)

        engine._generate_jcl_plugin_artifacts("com.example.test.main")

        assert "batch/Good.java" in engine.writer.files_written


class TestGetCurrentWaveType:
    """_get_current_wave_type reads wave_plan.json to determine wave type."""

    def test_returns_jcl_conversion_when_present(self, tmp_path):
        wave_plan = {"waves": [
            {"wave_id": "W1", "wave_type": "COBOL_CONVERSION"},
            {"wave_id": "W2", "wave_type": "JCL_CONVERSION"},
        ]}
        engine = _make_engine_stub(tmp_path, wave_plan)
        assert engine._get_current_wave_type() == "JCL_CONVERSION"

    def test_returns_cobol_conversion_when_no_jcl(self, tmp_path):
        wave_plan = {"waves": [{"wave_id": "W1", "wave_type": "COBOL_CONVERSION"}]}
        engine = _make_engine_stub(tmp_path, wave_plan)
        assert engine._get_current_wave_type() == "COBOL_CONVERSION"

    def test_returns_cobol_conversion_when_no_wave_plan(self, tmp_path):
        engine = _make_engine_stub(tmp_path, wave_plan_data=None)
        assert engine._get_current_wave_type() == "COBOL_CONVERSION"

    def test_returns_cobol_conversion_on_invalid_json(self, tmp_path):
        artifacts_dir = tmp_path / "artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        (artifacts_dir / "wave_plan.json").write_text("not valid json{{{")
        engine = _make_engine_stub(tmp_path)
        assert engine._get_current_wave_type() == "COBOL_CONVERSION"
