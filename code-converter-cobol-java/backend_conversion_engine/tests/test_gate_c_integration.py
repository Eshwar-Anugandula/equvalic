"""
Integration and wiring tests for Gate C (P3).

Complements ``test_gate_c_properties.py`` (order/convergence properties).
"""

from __future__ import annotations

import pytest


def test_gate_c_result_for_stop_ship_empty():
    from core.gate_c.config_resolver import gate_c_result_for_stop_ship

    r = gate_c_result_for_stop_ship(None)
    assert r["compilation_errors"] == []
    assert r["gate_c_phase8"] is None


def test_gate_c_result_for_stop_ship_with_errors():
    from core.gate_c.config_resolver import gate_c_result_for_stop_ship

    r = gate_c_result_for_stop_ship(
        {
            "phase8_ran": True,
            "full_engine_result": {
                "compilation_errors": [
                    {"message": "bad", "file": "a.java", "line": 1, "column": 0}
                ],
            },
        }
    )
    assert len(r["compilation_errors"]) == 1
    assert r["gate_c_phase8"]["phase8_ran"] is True


def test_naming_helpers():
    from core.gate_c.naming_helpers import to_camel_case, to_pascal_case

    assert to_camel_case("WS_FIELD_NAME") == "wsFieldName"
    assert to_pascal_case("foo_bar") == "FooBar"


@pytest.mark.integration
def test_ensure_compilation_success_trivial_maven_project(tmp_path):
    """Minimal Maven project should reach compilation success within Gate C."""
    from core.docker_maven import check_maven_available

    if not check_maven_available()[1]:
        pytest.skip("Maven (local or Docker) not available")

    pom = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.example</groupId>
  <artifactId>gate-c-it</artifactId>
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
    (src / "Ok.java").write_text(
        "package com.example;\npublic final class Ok {\n"
        "  private Ok() {}\n"
        "  public static void main(String[] args) { }\n"
        "}\n",
        encoding="utf-8",
    )

    from core.automatic_type_consistency_engine import AutomaticTypeConsistencyEngine

    eng = AutomaticTypeConsistencyEngine(max_fix_iterations=1)
    out = eng.ensure_compilation_success(str(tmp_path))
    assert out.get("success") is True, out.get("compilation_errors", [])[:3]
