"""SnapshotManager tree copy: skip target/, explicit mkdir (Windows ENOENT fix)."""

from __future__ import annotations

from pathlib import Path

from core.snapshot_manager import SnapshotManager


def test_copytree_merge_skips_target_and_copies_sources(tmp_path: Path) -> None:
    src = tmp_path / "PROG-module"
    (src / "src" / "main" / "java").mkdir(parents=True)
    java_file = src / "src" / "main" / "java" / "App.java"
    java_file.write_text("class App {}", encoding="utf-8")
    deep = (
        src
        / "target"
        / "maven-status"
        / "maven-compiler-plugin"
        / "compile"
        / "default-compile"
    )
    deep.mkdir(parents=True)
    (deep / "createdFiles.lst").write_text("x", encoding="utf-8")

    dst = tmp_path / "snap" / "module"
    SnapshotManager._copytree_merge(src, dst)

    assert (dst / "src" / "main" / "java" / "App.java").is_file()
    assert not (dst / "target").exists()


def test_create_snapshot_uses_merge_without_target(tmp_path: Path) -> None:
    prog = "DATEDAYS"
    mod = tmp_path / f"{prog}-module"
    (mod / "pom").mkdir(parents=True)
    (mod / "pom" / "pom.xml").write_text("<project/>", encoding="utf-8")
    tgt = mod / "target" / "maven-status"
    tgt.mkdir(parents=True)
    (tgt / "x.lst").write_text("y", encoding="utf-8")

    mgr = SnapshotManager(tmp_path)
    sid = mgr.create_snapshot(prog)
    assert sid is not None
    snap_mod = tmp_path / ".snapshots" / prog / sid / "module"
    assert (snap_mod / "pom" / "pom.xml").is_file()
    assert not (snap_mod / "target").exists()
