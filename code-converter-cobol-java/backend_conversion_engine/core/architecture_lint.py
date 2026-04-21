"""
Post-generation architecture lint: Spring component scan vs @Service locations.

Catches regressions where MainApplication.scanBasePackages omits packages that
contain generated services (a common multi-module / manifest drift failure).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)


def _parse_scan_packages(main_java: str) -> List[str]:
    m = re.search(r"scanBasePackages\s*=\s*\{([\s\S]*?)\}\s*\)", main_java)
    if not m:
        return []
    return re.findall(r'"([^"]+)"', m.group(1))


def _package_from_java_source(text: str) -> Optional[str]:
    m = re.search(r"^\s*package\s+([\w.]+)\s*;", text, re.MULTILINE)
    return m.group(1) if m else None


def _package_covered(package: str, roots: List[str]) -> bool:
    for r in roots:
        if package == r or package.startswith(r + "."):
            return True
    return False


def run_architecture_lint(project_root: Path) -> List[str]:
    """
    Walk ``project_root`` for ``MainApplication.java`` files and verify every
    concrete ``*Service.java`` that declares ``@Service`` lives under at least
    one ``scanBasePackages`` root in the same Maven module.

    Returns a list of human-readable violation messages (empty if OK).
    """
    errors: List[str] = []
    root = project_root.resolve()
    if not root.is_dir():
        return [f"architecture_lint: not a directory: {root}"]

    for main_path in root.rglob("MainApplication.java"):
        try:
            rel = main_path.relative_to(root)
        except ValueError:
            rel = main_path
        parts = main_path.parts
        if "src" not in parts:
            continue
        try:
            si = parts.index("src")
            if si + 1 >= len(parts) or parts[si + 1] != "main":
                continue
        except IndexError:
            continue

        try:
            body = main_path.read_text(encoding="utf-8")
        except OSError as e:
            errors.append(f"{rel}: read failed: {e}")
            continue

        roots = _parse_scan_packages(body)
        if not roots:
            errors.append(f"{rel}: could not parse scanBasePackages")
            continue

        src_dir = main_path
        while src_dir.name != "src" and src_dir != src_dir.parent:
            src_dir = src_dir.parent
        if src_dir.name != "src":
            continue
        java_root = src_dir / "main" / "java"
        if not java_root.is_dir():
            continue

        for svc_path in java_root.rglob("*Service.java"):
            try:
                stext = svc_path.read_text(encoding="utf-8")
            except OSError:
                continue
            if "@Service" not in stext and "@Component" not in stext:
                continue
            if re.search(r"\binterface\s+\w*Service\b", stext):
                continue
            pkg = _package_from_java_source(stext)
            if not pkg:
                continue
            if not _package_covered(pkg, roots):
                try:
                    srel = svc_path.relative_to(root)
                except ValueError:
                    srel = svc_path
                errors.append(
                    f"{srel}: package {pkg!r} not under scanBasePackages {roots!r} "
                    f"(see {rel})"
                )

    if errors:
        logger.warning(
            "[architecture_lint] %d issue(s) in %s", len(errors), root
        )
    return errors
