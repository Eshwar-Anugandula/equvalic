"""
Gate A Phase 7: Spring component-scan coverage audit.

Compares ``@Component`` / ``@Service`` / ``@Repository`` (and web stereotypes)
declared in generated Java sources against ``scanBasePackages`` roots derived
from the manifest (same logic as ``MainApplication``).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from core.manifest_topology import derive_scan_base_packages

logger = logging.getLogger(__name__)

_PACKAGE_LINE = re.compile(r"^\s*package\s+([\w.]+)\s*;")
_BEAN_MARKERS = (
    "@Service",
    "@Repository",
    "@Component",
    "@RestController",
    "@Controller",
)


def _read_text_limited(path: Path, max_bytes: int = 262_144) -> str:
    try:
        data = path.read_bytes()[:max_bytes]
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def _bean_packages_in_source(java_source: str) -> Set[str]:
    """Return package names for files that declare a Spring bean stereotype."""
    if not any(m in java_source for m in _BEAN_MARKERS):
        return set()
    pkg_match = _PACKAGE_LINE.search(java_source)
    if not pkg_match:
        return set()
    pkg = pkg_match.group(1).strip()
    if not pkg:
        return set()
    return {pkg}


def _package_under_any_root(package: str, roots: List[str]) -> bool:
    for root in roots:
        r = (root or "").strip()
        if not r:
            continue
        if package == r or package.startswith(r + "."):
            return True
    return False


def audit_component_scan_coverage(
    project_root: Path,
    manifest: Dict[str, Any],
    group_id: str,
    consolidated_program_name: Optional[str],
) -> List[str]:
    """Walk generated ``**/src/main/java/**/*.java`` and warn when a Spring
    bean's package is not under any ``scanBasePackages`` root.

    Returns a list of human-readable warning strings (empty when no issues).
    """
    roots = derive_scan_base_packages(manifest, group_id, consolidated_program_name)
    if not roots:
        return []

    java_root = Path(project_root)
    if not java_root.is_dir():
        return [f"[Gate A Phase 7] Project root not found: {project_root}"]

    java_files = list(java_root.glob("**/src/main/java/**/*.java"))
    if not java_files:
        return []

    warnings: List[str] = []
    seen_bad: Set[str] = set()

    for java_path in sorted(java_files):
        if not java_path.is_file():
            continue
        text = _read_text_limited(java_path)
        for pkg in _bean_packages_in_source(text):
            if _package_under_any_root(pkg, roots):
                continue
            key = f"{pkg}::{java_path.relative_to(java_root)}"
            if key in seen_bad:
                continue
            seen_bad.add(key)
            rel = java_path.relative_to(java_root)
            warnings.append(
                f"[Gate A Phase 7] Spring bean in package `{pkg}` may not be "
                f"component-scanned (file `{rel}`). "
                f"scanBasePackages roots: {', '.join(roots)}"
            )

    return warnings


def log_component_scan_audit(
    project_root: Path,
    manifest: Dict[str, Any],
    group_id: str,
    consolidated_program_name: Optional[str],
) -> Tuple[List[str], int]:
    """Run audit and log warnings. Returns ``(warnings, count)``."""
    msgs = audit_component_scan_coverage(
        project_root, manifest, group_id, consolidated_program_name,
    )
    for w in msgs:
        if w.startswith("[Gate A Phase 7]"):
            logger.warning("  %s", w)
        else:
            logger.info("  %s", w)
    return msgs, len(msgs)
