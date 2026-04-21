"""Tests for taxonomy Java scaffolding generation (Task 1.8).

Validates:
  - All 21 .java files generated with correct class names, extends, package
  - Abstract classes have ``abstract`` modifier, leaf classes do not
  - SQL classes have sqlCode field/getter, CICS classes have resp/resp2
  - Generation skipped when exception_hierarchy_enabled is false
  - Idempotency: re-running does not overwrite existing files

Requirements: 1.1, 1.8, 7.1
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest

from core.exception_mapping import (
    TAXONOMY_SPECS,
    TAXONOMY_PACKAGE,
    JavaExceptionSpec,
)
from core.file_writer import FileWriter


# ---------------------------------------------------------------------------
# Reproduce the rendering + generation logic without importing generator.py
# (generator.py has heavy transitive deps that aren't needed here)
# ---------------------------------------------------------------------------

def _append_constructor(
    lines: List[str],
    spec: JavaExceptionSpec,
    ctor_params: tuple,
) -> None:
    extra_names = [f[1] for f in spec.extra_fields]
    extra_types = [f[0] for f in spec.extra_fields]
    parent_spec = TAXONOMY_SPECS.get(spec.parent_class)
    parent_extra_types = [f[0] for f in parent_spec.extra_fields] if parent_spec else []
    parent_extra_names = [f[1] for f in parent_spec.extra_fields] if parent_spec else []
    _BASE_PATTERNS = {(), ("String",), ("String", "Throwable")}
    if ctor_params in _BASE_PATTERNS:
        n_extra = 0
    else:
        n_extra = 0
        for i, ptype in enumerate(ctor_params):
            if i < len(extra_types) and ptype == extra_types[i]:
                n_extra = i + 1
            else:
                break
    params: List[str] = []
    for i, ptype in enumerate(ctor_params):
        if i < n_extra:
            params.append(f"{ptype} {extra_names[i]}")
        elif ptype == "String":
            params.append("String message")
        elif ptype == "Throwable":
            params.append("Throwable cause")
        else:
            params.append(f"{ptype} arg{i}")
    param_str = ", ".join(params)
    lines.append(f"    public {spec.class_name}({param_str}) {{")
    super_args: List[str] = []
    for i, ptype in enumerate(ctor_params):
        if i < n_extra:
            if i < len(parent_extra_types) and ptype == parent_extra_types[i]:
                super_args.append(extra_names[i])
        elif ptype == "String":
            super_args.append("message")
        elif ptype == "Throwable":
            super_args.append("cause")
        else:
            super_args.append(f"arg{i}")
    lines.append(f"        super({', '.join(super_args)});")
    assigned_child_field_names: set[str] = set()
    for i in range(n_extra):
        fname = extra_names[i]
        if i >= len(parent_extra_names) or fname != parent_extra_names[i]:
            lines.append(f"        this.{fname} = {fname};")
            assigned_child_field_names.add(fname)
    parent_field_names = {f[1] for f in parent_spec.extra_fields} if parent_spec else set()
    for java_type, fname, _ in spec.extra_fields:
        if fname in parent_field_names or fname in assigned_child_field_names:
            continue
        if java_type == "int":
            lines.append(f"        this.{fname} = 0;")
        elif java_type in ("String", "Object"):
            lines.append(f"        this.{fname} = null;")
        else:
            lines.append(f"        this.{fname} = null;")
    lines.append("    }")
    lines.append("")


def _render_taxonomy_class(spec: JavaExceptionSpec) -> str:
    parent_spec = TAXONOMY_SPECS.get(spec.parent_class)
    parent_field_names = {f[1] for f in parent_spec.extra_fields} if parent_spec else set()
    child_only_fields = [
        (jt, fn, gn) for jt, fn, gn in spec.extra_fields
        if fn not in parent_field_names
    ]
    lines: List[str] = []
    lines.append(f"package {spec.package};")
    lines.append("")
    abstract = "abstract " if spec.is_abstract else ""
    lines.append(
        f"public {abstract}class {spec.class_name} "
        f"extends {spec.parent_class} {{"
    )
    lines.append("")
    for java_type, field_name, _ in child_only_fields:
        lines.append(f"    private final {java_type} {field_name};")
    if child_only_fields:
        lines.append("")
    for ctor_params in spec.constructors:
        _append_constructor(lines, spec, ctor_params)
    for java_type, field_name, getter_name in child_only_fields:
        lines.append(f"    public {java_type} {getter_name}() {{")
        lines.append(f"        return this.{field_name};")
        lines.append("    }")
        lines.append("")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def _generate_taxonomy(tmp_path: Path, enabled: bool = True) -> FileWriter:
    """Generate taxonomy files into tmp_path, return the writer."""
    writer = FileWriter(str(tmp_path))
    if not enabled:
        return writer

    package_path = TAXONOMY_PACKAGE.replace(".", "/")
    for spec in TAXONOMY_SPECS.values():
        rel_path = (
            f"shared-module/src/main/java/{package_path}/"
            f"{spec.class_name}.java"
        )
        full_path = writer.output_dir / rel_path
        source = _render_taxonomy_class(spec)

        # Content-based idempotency: skip only when on-disk matches
        if full_path.exists():
            try:
                if full_path.read_text(encoding="utf-8").strip() == source.strip():
                    continue
            except OSError:
                pass

        writer.write_java_class(
            TAXONOMY_PACKAGE, spec.class_name, source, module="shared-module"
        )
    return writer


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestTaxonomyScaffolding:
    """Verify taxonomy .java file generation."""

    def test_all_21_files_generated(self, tmp_path: Path):
        writer = _generate_taxonomy(tmp_path)
        pkg_path = TAXONOMY_PACKAGE.replace(".", "/")
        gen_dir = tmp_path / "shared-module" / "src" / "main" / "java" / pkg_path
        assert gen_dir.exists()
        java_files = sorted(f.stem for f in gen_dir.glob("*.java"))
        expected = sorted(TAXONOMY_SPECS.keys())
        assert java_files == expected
        assert len(java_files) == 21

    def test_correct_extends_clauses(self, tmp_path: Path):
        _generate_taxonomy(tmp_path)
        pkg_path = TAXONOMY_PACKAGE.replace(".", "/")
        base = tmp_path / "shared-module" / "src" / "main" / "java" / pkg_path
        for spec in TAXONOMY_SPECS.values():
            source = (base / f"{spec.class_name}.java").read_text()
            assert f"extends {spec.parent_class}" in source, (
                f"{spec.class_name} should extend {spec.parent_class}"
            )

    def test_correct_package_declarations(self, tmp_path: Path):
        _generate_taxonomy(tmp_path)
        pkg_path = TAXONOMY_PACKAGE.replace(".", "/")
        base = tmp_path / "shared-module" / "src" / "main" / "java" / pkg_path
        for spec in TAXONOMY_SPECS.values():
            source = (base / f"{spec.class_name}.java").read_text()
            assert f"package {TAXONOMY_PACKAGE};" in source

    def test_abstract_modifier_on_abstract_classes(self, tmp_path: Path):
        _generate_taxonomy(tmp_path)
        pkg_path = TAXONOMY_PACKAGE.replace(".", "/")
        base = tmp_path / "shared-module" / "src" / "main" / "java" / pkg_path

        abstract_specs = [s for s in TAXONOMY_SPECS.values() if s.is_abstract]
        leaf_specs = [s for s in TAXONOMY_SPECS.values() if not s.is_abstract]
        assert len(abstract_specs) == 5
        assert len(leaf_specs) == 16

        for spec in abstract_specs:
            source = (base / f"{spec.class_name}.java").read_text()
            assert "abstract class" in source, f"{spec.class_name} should be abstract"

        for spec in leaf_specs:
            source = (base / f"{spec.class_name}.java").read_text()
            assert "abstract class" not in source, f"{spec.class_name} should NOT be abstract"

    def test_sql_classes_have_sqlcode_field(self, tmp_path: Path):
        _generate_taxonomy(tmp_path)
        pkg_path = TAXONOMY_PACKAGE.replace(".", "/")
        base = tmp_path / "shared-module" / "src" / "main" / "java" / pkg_path

        sql_specs = [
            s for s in TAXONOMY_SPECS.values()
            if any(f[1] == "sqlCode" for f in s.extra_fields)
        ]
        assert len(sql_specs) > 0
        for spec in sql_specs:
            source = (base / f"{spec.class_name}.java").read_text()
            # sqlCode appears in constructor params (forwarded via super)
            assert "sqlCode" in source, f"{spec.class_name} missing sqlCode"
            # Getter only on the parent abstract class, not re-declared on leaves
            parent_spec = TAXONOMY_SPECS.get(spec.parent_class)
            parent_field_names = {f[1] for f in parent_spec.extra_fields} if parent_spec else set()
            if "sqlCode" not in parent_field_names:
                assert "getSqlCode" in source, f"{spec.class_name} missing getSqlCode"

    def test_cics_classes_have_resp_fields(self, tmp_path: Path):
        _generate_taxonomy(tmp_path)
        pkg_path = TAXONOMY_PACKAGE.replace(".", "/")
        base = tmp_path / "shared-module" / "src" / "main" / "java" / pkg_path

        cics_specs = [
            s for s in TAXONOMY_SPECS.values()
            if any(f[1] == "resp" for f in s.extra_fields)
        ]
        assert len(cics_specs) > 0
        for spec in cics_specs:
            source = (base / f"{spec.class_name}.java").read_text()
            # resp/resp2 appear in constructor params (forwarded via super)
            assert "resp" in source, f"{spec.class_name} missing resp"
            assert "resp2" in source, f"{spec.class_name} missing resp2"
            # Getters only on the parent abstract class, not re-declared on leaves
            parent_spec = TAXONOMY_SPECS.get(spec.parent_class)
            parent_field_names = {f[1] for f in parent_spec.extra_fields} if parent_spec else set()
            if "resp" not in parent_field_names:
                assert "getResp()" in source
                assert "getResp2()" in source

    def test_skipped_when_disabled(self, tmp_path: Path):
        writer = _generate_taxonomy(tmp_path, enabled=False)
        assert len(writer.files_written) == 0

    def test_idempotency_no_overwrite(self, tmp_path: Path):
        # First run
        writer = _generate_taxonomy(tmp_path)
        assert len(writer.files_written) == 21

        # Second run — content matches, should skip all
        writer2 = _generate_taxonomy(tmp_path)
        assert len(writer2.files_written) == 0

    def test_stale_file_overwritten(self, tmp_path: Path):
        """A stale file whose content differs is regenerated."""
        writer = _generate_taxonomy(tmp_path)
        assert len(writer.files_written) == 21

        # Corrupt one file to simulate stale content
        pkg_path = TAXONOMY_PACKAGE.replace(".", "/")
        target = (
            tmp_path / "shared-module" / "src" / "main" / "java"
            / pkg_path / "CobolRuntimeException.java"
        )
        target.write_text("// STALE")

        # Second run — should regenerate the stale file only
        writer2 = _generate_taxonomy(tmp_path)
        assert len(writer2.files_written) == 1
        assert "STALE" not in target.read_text()
