"""
Snapshot Manager — disk-based snapshot and rollback for per-program retry.

Creates timestamped snapshots of a program's module directory and conversion
reports before each retry.  Supports restore (rollback), listing, pruning,
and active-flag management.

Standalone module with zero dependencies on RetryOrchestrator (Req 9.4).
All path construction uses pathlib.Path (Req 1.5).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.naming_utils import NamingUtils
from utils.path_utils import fix_long_path, safe_mkdir, safe_write_text

logger = logging.getLogger(__name__)

# Report files that are captured/restored alongside the module directory.
_REPORT_FILES = [
    "conversion_report.json",
    "gate_d_feedback.json",
    "semantic_equivalence_report.json",
    "testing_report.json",
]

# Build output dirs — not needed for source rollback; skipping avoids Windows
# copytree failures on deep paths under target/ (e.g. maven-compiler-plugin lst files).
_SNAPSHOT_IGNORE_DIR_NAMES = frozenset({
    "target",
    "build",
    ".git",
    "__pycache__",
    ".idea",
})

_METHOD_SIG_RE = re.compile(
    r'^\s*'
    r'(?:(?:public|protected|private)\s+)?'           # access modifier (optional)
    r'(?:(?:static|final|synchronized|abstract)\s+)*'  # other modifiers
    r'(?:[\w<>\[\],\s]+)\s+'                           # return type
    r'(\w+)'                                            # method name (capture group 1)
    r'\s*\([^)]*\)'                                     # parameters
    r'(?:\s*throws\s+[\w,\s]+)?'                       # throws clause (optional)
    r'\s*\{'                                            # opening brace
)


class SnapshotNotFoundError(Exception):
    """Raised when a requested snapshot does not exist."""
    pass


class SnapshotManager:
    """Manages disk-based snapshots of program module directories and reports."""

    def __init__(self, output_dir: Path, retention_limit: int = 3):
        self.output_dir = Path(output_dir)
        # Environment variable overrides the caller-supplied default (Req 2.3).
        env_limit = os.environ.get("SNAPSHOT_RETENTION_LIMIT")
        if env_limit is not None:
            try:
                self.retention_limit = max(1, int(env_limit))
            except (ValueError, TypeError):
                self.retention_limit = retention_limit
        else:
            self.retention_limit = retention_limit

    # ── Public API ───────────────────────────────────────────────────

    def create_snapshot(
        self,
        program_name: str,
        before_metrics: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """Create a timestamped snapshot of the program's module dir and reports.

        Returns the snapshot_id (filesystem-safe ISO-8601) or ``None`` if the
        module directory does not exist (Req 1.4).
        """
        module_dir = self._module_dir(program_name)
        if not module_dir.is_dir():
            logger.warning(
                "[Snapshot] Module directory does not exist for %s — skipping snapshot",
                program_name,
            )
            return None

        snapshot_id = self._generate_snapshot_id()
        snap_dir = self._snapshots_dir(program_name) / snapshot_id
        snap_module = snap_dir / "module"
        snap_reports = snap_dir / "reports"

        # Copy module directory (Req 1.1, 1.5)
        self._copytree_merge(module_dir, snap_module)

        # Copy reports (Req 1.2)
        safe_mkdir(snap_reports)
        self._copy_reports(snap_reports, program_name)

        # Write manifest (Req 1.3)
        metrics = before_metrics or {}
        self._write_manifest(snap_dir, program_name, snapshot_id, metrics, is_active=False)

        logger.info("[Snapshot] Created snapshot %s for %s", snapshot_id, program_name)

        # Prune old snapshots (Req 2.1, 2.2)
        self._prune_snapshots(program_name)

        return snapshot_id

    def restore_snapshot(
        self,
        program_name: str,
        snapshot_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Restore a program from a snapshot.

        If *snapshot_id* is ``None``, restores the most recent snapshot.
        Before restoring, snapshots the current state so the regressed
        version is recoverable (Req 3.6).

        Returns the restored snapshot's manifest dict.
        Raises ``SnapshotNotFoundError`` if the snapshot is not found.
        """
        if snapshot_id is None:
            snapshot_id = self.get_latest_snapshot_id(program_name)
            if snapshot_id is None:
                raise SnapshotNotFoundError(
                    f"No snapshots exist for program '{program_name}'"
                )

        snap_dir = self._snapshots_dir(program_name) / snapshot_id
        if not snap_dir.is_dir():
            raise SnapshotNotFoundError(
                f"Snapshot '{snapshot_id}' not found for program '{program_name}'"
            )

        manifest = self._read_manifest(snap_dir)
        if manifest is None:
            raise SnapshotNotFoundError(
                f"Snapshot manifest missing or corrupt for '{snapshot_id}'"
            )

        # Snapshot the current (regressed) state before restoring (Req 3.6)
        module_dir = self._module_dir(program_name)
        if module_dir.is_dir():
            self.create_snapshot(program_name, before_metrics=self._current_metrics(program_name))

        # Restore module directory (Req 3.1)
        snap_module = snap_dir / "module"
        if snap_module.is_dir():
            if module_dir.is_dir():
                shutil.rmtree(str(module_dir))
            self._copytree_merge(snap_module, module_dir)

        # Restore reports (Req 3.2)
        snap_reports = snap_dir / "reports"
        if snap_reports.is_dir():
            self._restore_reports(snap_reports)

        # Update active flags (Req 3.3)
        self._set_active_flag(program_name, snapshot_id)

        logger.info("[Snapshot] Restored snapshot %s for %s", snapshot_id, program_name)
        return manifest

    def list_snapshots(self, program_name: str) -> List[Dict[str, Any]]:
        """List all snapshots for a program, sorted by created_at descending."""
        snaps_root = self._snapshots_dir(program_name)
        if not snaps_root.is_dir():
            return []

        manifests: List[Dict[str, Any]] = []
        for entry in snaps_root.iterdir():
            if entry.is_dir():
                m = self._read_manifest(entry)
                if m is not None:
                    manifests.append(m)
                else:
                    # Treat missing manifest as minimal entry (Req 2.4)
                    manifests.append({
                        "snapshot_id": entry.name,
                        "program_name": program_name,
                        "created_at": "1970-01-01T00:00:00+00:00",
                        "compilation_error_count": 0,
                        "gate_failed": None,
                        "semantic_coverage_pct": 0.0,
                        "test_pass_count": 0,
                        "is_active": False,
                    })

        manifests.sort(key=lambda m: m.get("created_at", ""), reverse=True)
        return manifests

    def get_latest_snapshot_id(self, program_name: str) -> Optional[str]:
        """Return the most recent snapshot_id for a program, or ``None``."""
        snapshots = self.list_snapshots(program_name)
        return snapshots[0]["snapshot_id"] if snapshots else None

    def read_method_from_snapshot(
        self,
        program_name: str,
        method_name: str,
        snapshot_id: Optional[str] = None,
    ) -> Optional[str]:
        """Extract a single method body from the snapshot Java file.

        Locates the service Java file in the snapshot's module/ directory,
        then uses brace-depth counting to extract the complete method body
        including annotations, Javadoc, signature, and closing brace.

        Returns None if snapshot/file/method not found.
        """
        if snapshot_id is None:
            snapshot_id = self.get_latest_snapshot_id(program_name)
            if snapshot_id is None:
                logger.warning(
                    "[Snapshot] No snapshots found for %s — cannot read method",
                    program_name,
                )
                return None

        snap_dir = self._snapshots_dir(program_name) / snapshot_id
        if not snap_dir.is_dir():
            logger.warning(
                "[Snapshot] Snapshot directory %s does not exist for %s",
                snapshot_id,
                program_name,
            )
            return None

        java_path = self._find_service_java_in_snapshot(program_name, snapshot_id)
        if java_path is None:
            return None

        content = java_path.read_text(encoding="utf-8")
        methods = self._extract_methods_from_java(content)
        return methods.get(method_name)

    def read_all_methods_from_snapshot(
        self,
        program_name: str,
        snapshot_id: Optional[str] = None,
    ) -> Dict[str, str]:
        """Extract all method bodies from the snapshot Java file in one pass.

        Returns {method_name: method_body_str} for every method found.
        Returns empty dict if snapshot/file not found.
        """
        if snapshot_id is None:
            snapshot_id = self.get_latest_snapshot_id(program_name)
            if snapshot_id is None:
                logger.warning(
                    "[Snapshot] No snapshots found for %s — cannot read methods",
                    program_name,
                )
                return {}

        java_path = self._find_service_java_in_snapshot(program_name, snapshot_id)
        if java_path is None:
            return {}

        content = java_path.read_text(encoding="utf-8")
        return self._extract_methods_from_java(content)

    # ── Private helpers ──────────────────────────────────────────────

    @staticmethod
    def _copytree_merge(src: Path, dst: Path) -> None:
        """Copy *src* tree into *dst* with explicit per-level mkdir (Windows-safe).

        Replaces ``shutil.copytree(..., dirs_exist_ok=True)`` which can raise
        ``shutil.Error`` with ENOENT on deep Maven ``target/`` paths. Skips
        ``target/`` and other build caches — sources + POM are enough to restore;
        Maven recreates ``target`` on the next compile.
        """
        if not src.is_dir():
            raise FileNotFoundError(f"Snapshot copy: source is not a directory: {src}")

        safe_mkdir(dst)
        src = src.resolve()
        dst = dst.resolve()

        for root, dirnames, filenames in os.walk(src, topdown=True):
            dirnames[:] = [d for d in dirnames if d not in _SNAPSHOT_IGNORE_DIR_NAMES]
            root_path = Path(root)
            rel = root_path.relative_to(src)
            dest_dir = dst if rel == Path(".") else dst / rel
            safe_mkdir(dest_dir)

            for name in filenames:
                sfile = root_path / name
                dfile = dest_dir / name
                if not sfile.is_file():
                    continue
                safe_mkdir(dfile.parent)
                shutil.copy2(str(fix_long_path(sfile)), str(fix_long_path(dfile)))

    def _snapshots_dir(self, program_name: str) -> Path:
        """Return .snapshots/{program_name}/ path."""
        return self.output_dir / ".snapshots" / program_name

    def _module_dir(self, program_name: str) -> Path:
        """Return {PROGRAM}-module/ path under output_dir.

        The output_dir from the RetryOrchestrator already points to the
        repo root (e.g. .../batch/repo/), so we just append the module name.
        """
        return self.output_dir / f"{program_name}-module"

    def _find_service_java_in_snapshot(
        self, program_name: str, snapshot_id: str
    ) -> Optional[Path]:
        """Locate the *Service.java file inside a snapshot's module/ tree.

        Walks ``.snapshots/{program_name}/{snapshot_id}/module/`` looking for
        ``{PascalCase(program_name)}Service.java``.

        Returns the :class:`~pathlib.Path` to the file, or ``None`` if the
        snapshot directory does not exist or the file is not found.
        """
        module_root = self._snapshots_dir(program_name) / snapshot_id / "module"
        if not module_root.is_dir():
            logger.warning(
                "[Snapshot] Module directory missing in snapshot %s for %s",
                snapshot_id,
                program_name,
            )
            return None

        target_name = f"{NamingUtils.to_pascal_case(program_name)}Service.java"
        for path in module_root.rglob(target_name):
            return path

        logger.warning(
            "[Snapshot] %s not found in snapshot %s module tree",
            target_name,
            snapshot_id,
        )
        return None

    def _extract_methods_from_java(self, java_content: str) -> Dict[str, str]:
        """Parse Java source using brace-depth counting.

        Scans line-by-line with a two-state machine (SCANNING → IN_METHOD).
        Captures annotations, Javadoc, method signature, and body through
        the matching closing brace.  Handles nested braces, string/char
        literals, single-line comments (``//``), and block comments
        (``/* ... */``).

        Returns ``{method_name: full_method_text}`` for every method found.
        """
        SCANNING = "SCANNING"
        IN_METHOD = "IN_METHOD"

        state = SCANNING
        brace_depth = 0
        in_block_comment = False

        # Buffers for annotations / Javadoc preceding a method signature
        prefix_lines: list[str] = []
        method_lines: list[str] = []
        current_method_name: str = ""
        results: Dict[str, str] = {}

        lines = java_content.splitlines(keepends=True)

        for line in lines:
            if state == SCANNING:
                stripped = line.strip()

                # Track block-comment state while scanning
                if in_block_comment:
                    prefix_lines.append(line)
                    if "*/" in stripped:
                        in_block_comment = False
                    continue

                # Javadoc or block comment start
                if stripped.startswith("/**") or stripped.startswith("/*"):
                    prefix_lines.append(line)
                    if "*/" not in stripped:
                        in_block_comment = True
                    continue

                # Annotation lines
                if stripped.startswith("@"):
                    prefix_lines.append(line)
                    continue

                # Try to match a method signature
                match = _METHOD_SIG_RE.match(line)
                if match:
                    current_method_name = match.group(1)
                    method_lines = list(prefix_lines)
                    method_lines.append(line)
                    prefix_lines = []

                    # Count opening brace on this line using the
                    # character-level scanner (handles literals/comments).
                    brace_depth = 0
                    brace_depth, in_block_comment = self._count_braces_in_line(
                        line, brace_depth, in_block_comment
                    )

                    if brace_depth <= 0:
                        # Single-line method (unlikely but possible)
                        results[current_method_name] = "".join(method_lines)
                        current_method_name = ""
                        method_lines = []
                    else:
                        state = IN_METHOD
                    continue

                # Non-annotation, non-comment, non-method line → reset prefix
                if stripped and not stripped.startswith("//"):
                    prefix_lines = []

            elif state == IN_METHOD:
                method_lines.append(line)
                brace_depth, in_block_comment = self._count_braces_in_line(
                    line, brace_depth, in_block_comment
                )

                if brace_depth <= 0:
                    results[current_method_name] = "".join(method_lines)
                    current_method_name = ""
                    method_lines = []
                    prefix_lines = []
                    state = SCANNING

        return results

    @staticmethod
    def _count_braces_in_line(
        line: str, depth: int, in_block_comment: bool
    ) -> tuple[int, bool]:
        """Count net brace depth change for *line*, skipping literals and comments.

        Returns ``(new_depth, still_in_block_comment)``.
        """
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]

            # --- block comment state ---
            if in_block_comment:
                if ch == "*" and i + 1 < n and line[i + 1] == "/":
                    in_block_comment = False
                    i += 2
                    continue
                i += 1
                continue

            # --- single-line comment ---
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                break  # rest of line is comment

            # --- block comment start ---
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                in_block_comment = True
                i += 2
                continue

            # --- string literal ---
            if ch == '"':
                i += 1
                while i < n and line[i] != '"':
                    if line[i] == "\\" and i + 1 < n:
                        i += 2  # skip escaped char
                    else:
                        i += 1
                i += 1  # skip closing quote
                continue

            # --- char literal ---
            if ch == "'":
                i += 1
                while i < n and line[i] != "'":
                    if line[i] == "\\" and i + 1 < n:
                        i += 2
                    else:
                        i += 1
                i += 1
                continue

            # --- braces ---
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1

            i += 1

        return depth, in_block_comment

    @staticmethod
    def _generate_snapshot_id() -> str:
        """Filesystem-safe ISO-8601 timestamp (colons → hyphens)."""
        return (
            datetime.now(timezone.utc)
            .strftime("%Y-%m-%dT%H-%M-%SZ")
        )

    def _write_manifest(
        self,
        snapshot_dir: Path,
        program_name: str,
        snapshot_id: str,
        metrics: Dict[str, Any],
        is_active: bool = False,
    ) -> None:
        """Write snapshot_manifest.json into the snapshot directory."""
        manifest = {
            "snapshot_id": snapshot_id,
            "program_name": program_name,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "compilation_error_count": metrics.get("compilation_error_count", 0),
            "gate_failed": metrics.get("gate_failed"),
            "semantic_coverage_pct": metrics.get("semantic_coverage_pct", 0.0),
            "test_pass_count": metrics.get("test_pass_count", 0),
            "is_active": is_active,
        }
        manifest_path = snapshot_dir / "snapshot_manifest.json"
        safe_mkdir(manifest_path.parent)
        safe_write_text(manifest_path, json.dumps(manifest, indent=2))

    def _read_manifest(self, snapshot_dir: Path) -> Optional[Dict[str, Any]]:
        """Read and parse snapshot_manifest.json. Returns ``None`` on failure."""
        manifest_path = snapshot_dir / "snapshot_manifest.json"
        if not manifest_path.is_file():
            return None
        try:
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("[Snapshot] Could not read manifest at %s: %s", manifest_path, exc)
            return None

    def _prune_snapshots(self, program_name: str) -> None:
        """Delete oldest snapshots exceeding retention_limit (Req 2.1, 2.2, 2.4)."""
        snapshots = self.list_snapshots(program_name)
        if len(snapshots) <= self.retention_limit:
            return

        # Snapshots are sorted newest-first; keep the first N, delete the rest.
        to_delete = snapshots[self.retention_limit:]
        for snap in to_delete:
            snap_dir = self._snapshots_dir(program_name) / snap["snapshot_id"]
            if snap_dir.is_dir():
                shutil.rmtree(str(snap_dir))
                logger.info(
                    "[Snapshot] Pruned snapshot %s for %s",
                    snap["snapshot_id"], program_name,
                )

    def _copy_reports(self, dest_reports_dir: Path, program_name: str) -> None:
        """Copy program-relevant report files into dest_reports_dir."""
        for report_name in _REPORT_FILES:
            src = self.output_dir / report_name
            if src.is_file():
                shutil.copy2(str(src), str(dest_reports_dir / report_name))

    def _restore_reports(self, snapshot_reports_dir: Path) -> None:
        """Copy report files from snapshot back to output_dir root."""
        for report_name in _REPORT_FILES:
            src = snapshot_reports_dir / report_name
            if src.is_file():
                shutil.copy2(str(src), str(self.output_dir / report_name))

    def _set_active_flag(self, program_name: str, active_snapshot_id: str) -> None:
        """Set is_active=True on the specified snapshot, False on all others."""
        snaps_root = self._snapshots_dir(program_name)
        if not snaps_root.is_dir():
            return
        for entry in snaps_root.iterdir():
            if not entry.is_dir():
                continue
            manifest = self._read_manifest(entry)
            if manifest is None:
                continue
            new_active = entry.name == active_snapshot_id
            if manifest.get("is_active") != new_active:
                manifest["is_active"] = new_active
                manifest_path = entry / "snapshot_manifest.json"
                safe_write_text(manifest_path, json.dumps(manifest, indent=2))

    def _current_metrics(self, program_name: str) -> Dict[str, Any]:
        """Best-effort read of current metrics from reports on disk."""
        metrics: Dict[str, Any] = {
            "compilation_error_count": 0,
            "gate_failed": None,
            "semantic_coverage_pct": 0.0,
            "test_pass_count": 0,
        }
        report_path = self.output_dir / "conversion_report.json"
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
                comp = report.get("compilation_report") or {}
                comp_progs = comp.get("programs") or {}
                prog_comp = (
                    comp_progs.get(program_name)
                    or comp_progs.get(program_name.upper())
                    or {}
                )
                metrics["compilation_error_count"] = prog_comp.get("compilation_errors", 0)
            except (json.JSONDecodeError, OSError):
                pass
        return metrics
