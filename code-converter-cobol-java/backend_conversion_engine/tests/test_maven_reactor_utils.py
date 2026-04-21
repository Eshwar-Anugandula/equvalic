"""Multi-module Maven reactor resolution (-pl / -am)."""

from pathlib import Path

import pytest

from core.maven_reactor_utils import (
    classpath_build_maven_args,
    find_nearest_pom_dir,
    is_reactor_aggregator_pom,
    resolve_maven_reactor_invocation,
)


def test_find_nearest_pom_dir(tmp_path):
    mod = tmp_path / "DATEDAYS-module" / "src" / "main" / "java"
    mod.mkdir(parents=True)
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    (tmp_path / "DATEDAYS-module" / "pom.xml").write_text("<project/>", encoding="utf-8")
    assert find_nearest_pom_dir(mod) == tmp_path / "DATEDAYS-module"


def test_resolve_child_module_gets_pl_am(tmp_path):
    parent = tmp_path / "repo"
    parent.mkdir()
    (parent / "pom.xml").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:m="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <packaging>pom</packaging>
  <modules>
    <module>DATEDAYS-module</module>
  </modules>
</project>""",
        encoding="utf-8",
    )
    child = parent / "DATEDAYS-module"
    child.mkdir()
    (child / "pom.xml").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <artifactId>DATEDAYS-module</artifactId>
  <parent>
    <groupId>x</groupId>
    <artifactId>root</artifactId>
    <version>1</version>
    <relativePath>../pom.xml</relativePath>
  </parent>
</project>""",
        encoding="utf-8",
    )

    root, args = resolve_maven_reactor_invocation(child)
    assert root == parent
    assert args == ["-pl", "DATEDAYS-module", "-am"]


def test_resolve_aggregator_root_no_extra_args(tmp_path):
    parent = tmp_path / "repo"
    parent.mkdir()
    (parent / "pom.xml").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <packaging>pom</packaging>
  <modules>
    <module>a</module>
  </modules>
</project>""",
        encoding="utf-8",
    )
    root, args = resolve_maven_reactor_invocation(parent)
    assert root == parent
    assert args == []


def test_is_reactor_aggregator_pom(tmp_path):
    pom = tmp_path / "pom.xml"
    pom.write_text(
        """<project xmlns="http://maven.apache.org/POM/4.0.0">
  <packaging>pom</packaging>
  <modules><module>x</module></modules>
</project>""",
        encoding="utf-8",
    )
    assert is_reactor_aggregator_pom(pom) is True


def test_classpath_build_maven_args_picks_module(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    (root / "pom.xml").write_text(
        """<project xmlns="http://maven.apache.org/POM/4.0.0">
  <packaging>pom</packaging>
  <modules>
    <module>shared-module</module>
    <module>DATEDAYS-module</module>
  </modules>
</project>""",
        encoding="utf-8",
    )
    for name in ("shared-module", "DATEDAYS-module"):
        d = root / name
        d.mkdir()
        (d / "pom.xml").write_text(
            f"""<project xmlns="http://maven.apache.org/POM/4.0.0">
  <artifactId>{name}</artifactId>
</project>""",
            encoding="utf-8",
        )
    args = classpath_build_maven_args(root)
    # Program modules are preferred over shared-module for classpath
    # resolution because they have richer dependency trees
    assert args == ["-pl", "DATEDAYS-module", "-am"]
