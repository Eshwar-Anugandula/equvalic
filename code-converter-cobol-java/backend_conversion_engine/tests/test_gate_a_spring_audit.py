"""Tests for Gate A Phase 7 component-scan audit."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.gate_a_spring_audit import audit_component_scan_coverage


def test_audit_warns_when_bean_package_not_under_scan_roots(tmp_path):
    root = tmp_path / "proj"
    java_dir = root / "src" / "main" / "java" / "com" / "orphan"
    java_dir.mkdir(parents=True)
    f = java_dir / "OrphanService.java"
    f.write_text(
        "package com.orphan.util;\n\n"
        "import org.springframework.stereotype.Service;\n\n"
        "@Service\n"
        "public class OrphanService {}\n",
        encoding="utf-8",
    )
    manifest = {}
    warnings = audit_component_scan_coverage(
        root, manifest, "com.company.cobolconversion", None,
    )
    assert any("com.orphan.util" in w for w in warnings)


def test_audit_silent_when_no_java_sources(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    manifest = {}
    assert audit_component_scan_coverage(
        root, manifest, "com.company.cobolconversion", None,
    ) == []
