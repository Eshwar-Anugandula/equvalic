"""
Integration: ``FileCompiler`` + Maven classpath resolution (real ``javac``).

Skipped when Maven is unavailable (same policy as Gate C integration tests).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core.docker_maven import check_maven_available
from core.file_compiler import FileCompiler


@pytest.mark.integration
def test_file_compiler_compiles_minimal_project(tmp_path: Path) -> None:
    if not check_maven_available()[1]:
        pytest.skip("Maven (local or Docker) not available")

    pom = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.example</groupId>
  <artifactId>file-level-it</artifactId>
  <version>1.0-SNAPSHOT</version>
  <properties>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
    <maven.compiler.release>17</maven.compiler.release>
  </properties>
</project>
"""
    (tmp_path / "pom.xml").write_text(pom, encoding="utf-8")
    src = tmp_path / "src" / "main" / "java" / "com" / "example"
    src.mkdir(parents=True)
    java = src / "Hello.java"
    java.write_text(
        "package com.example;\npublic final class Hello {\n"
        "  private Hello() {}\n"
        "}\n",
        encoding="utf-8",
    )

    fc = FileCompiler(maven_preference="auto", javac_options=[], log_per_file=True)
    result = fc.compile_files(tmp_path, [java], log_name="PHASE1_compile.log")

    assert result.get("success") is True, result
    assert (tmp_path / "target" / "classes" / "com" / "example" / "Hello.class").is_file()
    log = tmp_path / "PHASE1_compile.log"
    assert log.is_file()
