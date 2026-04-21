"""Unit tests for program-scoped Java file selection (file-level compilation)."""

from __future__ import annotations

from pathlib import Path

import pytest

from core.program_java_selection import (
    java_paths_for_program,
    stem_matches_program,
)
from utils.naming_utils import NamingUtils


@pytest.fixture
def naming():
    return NamingUtils()


def test_stem_matches_program_exact_suffixes():
    assert stem_matches_program("CustmastService", "Custmast")
    assert stem_matches_program("CustmastProgramContext", "Custmast")
    assert stem_matches_program("CustmastCicsService", "Custmast")
    assert not stem_matches_program("CustomerService", "Custmast")
    assert not stem_matches_program("CustmastService", "Cust")
    assert stem_matches_program("CustService", "Cust")


def test_java_paths_prefers_program_module_dir(tmp_path, naming):
    mod = tmp_path / "prog-module" / "src" / "main" / "java" / "x"
    mod.mkdir(parents=True)
    a = mod / "A.java"
    b = mod / "B.java"
    a.write_text("class A {}", encoding="utf-8")
    b.write_text("class B {}", encoding="utf-8")
    rel = [str(a.relative_to(tmp_path)), str(b.relative_to(tmp_path))]
    out = java_paths_for_program(
        tmp_path, "prog", rel, to_pascal_case=naming.to_pascal_case
    )
    assert set(out) == {a, b}


def test_java_paths_main_module_stem_filter_not_loose_prefix(tmp_path, naming):
    base = tmp_path / "main-module" / "src" / "main" / "java" / "com" / "co"
    base.mkdir(parents=True)
    good = base / "CustmastService.java"
    bad = base / "CustomerService.java"
    good.write_text("package com.co;\nclass CustmastService {}", encoding="utf-8")
    bad.write_text("package com.co;\nclass CustomerService {}", encoding="utf-8")
    rel = [
        str(good.relative_to(tmp_path)),
        str(bad.relative_to(tmp_path)),
    ]
    out = java_paths_for_program(
        tmp_path, "CUSTMAST", rel, to_pascal_case=naming.to_pascal_case
    )
    assert out == [good]


def test_java_paths_fallback_prefix_when_short_name(tmp_path, naming):
    """Very short Pascal prefix keeps a conservative fallback."""
    base = tmp_path / "main-module" / "src" / "main" / "java"
    base.mkdir(parents=True)
    f = base / "AbService.java"
    f.write_text("class AbService {}", encoding="utf-8")
    rel = [str(f.relative_to(tmp_path))]
    out = java_paths_for_program(
        tmp_path, "AB", rel, to_pascal_case=naming.to_pascal_case
    )
    assert f in out
