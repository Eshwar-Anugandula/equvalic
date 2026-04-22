from pathlib import Path
from types import SimpleNamespace


def test_validate_pom_deps_resolvable_uses_reactor_root(monkeypatch, tmp_path):
    from core.generator import ConversionEngine
    import core.docker_maven as docker_maven
    import core.maven_reactor_utils as reactor_utils
    import subprocess

    engine = ConversionEngine.__new__(ConversionEngine)
    engine.consolidated_program_name = "DATECALC"
    engine.writer = SimpleNamespace(output_dir=tmp_path / "batch" / "repo")

    captured = {}

    def fake_check_maven_available():
        return ("local", True)

    def fake_resolve_maven_command():
        return "mvn"

    def fake_resolve_maven_reactor_invocation(path):
        captured["module_path"] = path
        return (tmp_path / "batch" / "repo", ["-pl", "DATECALC-module", "-am"])

    def fake_run(cmd, cwd, capture_output, text, timeout):
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(docker_maven, "check_maven_available", fake_check_maven_available)
    monkeypatch.setattr(docker_maven, "resolve_maven_command", fake_resolve_maven_command)
    monkeypatch.setattr(
        reactor_utils,
        "resolve_maven_reactor_invocation",
        fake_resolve_maven_reactor_invocation,
    )
    monkeypatch.setattr(subprocess, "run", fake_run)

    engine._validate_pom_deps_resolvable()

    assert captured["module_path"] == engine.writer.output_dir / "DATECALC-module"
    assert captured["cwd"] == str(tmp_path / "batch" / "repo")
    assert captured["cmd"] == [
        "mvn",
        "-pl",
        "DATECALC-module",
        "-am",
        "dependency:resolve",
        "-q",
        "--no-transfer-progress",
    ]
