from pathlib import Path
from unittest.mock import Mock

from core import docker_maven


def test_compile_project_returns_parsed_errors_on_failed_compile(monkeypatch, tmp_path: Path):
    project_path = tmp_path / "repo"
    project_path.mkdir()
    (project_path / "pom.xml").write_text("<project/>", encoding="utf-8")

    monkeypatch.setattr(docker_maven, "check_maven_available", lambda preference=None: ("local", True))
    monkeypatch.setattr(docker_maven, "resolve_maven_command", lambda: "mvn")
    monkeypatch.setattr(
        docker_maven,
        "resolve_maven_reactor_invocation",
        lambda path: (Path(path), []),
    )

    fake_result = Mock(
        returncode=1,
        stdout="[\x1b[1;31mERROR\x1b[m] "
        "/workspace/repo/src/main/java/com/example/CustomerRepository.java:[18,5] cannot find symbol\n"
        "[\x1b[1;31mERROR\x1b[m]   symbol:   class Optional\n"
        "[\x1b[1;31mERROR\x1b[m]   location: interface com.example.CustomerRepository\n",
        stderr="",
    )
    monkeypatch.setattr(docker_maven.subprocess, "run", lambda *args, **kwargs: fake_result)

    result = docker_maven.compile_project(project_path, clean_first=False)

    assert result["success"] is False
    assert len(result["errors"]) == 1
    assert result["errors"][0]["line"] == 18
    assert "Optional" in result["errors"][0]["message"]
