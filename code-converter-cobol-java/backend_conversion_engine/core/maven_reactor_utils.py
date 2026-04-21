"""
Multi-module Maven reactor helpers.

Building a single child module (e.g. ``DATEDAYS-module``) in isolation makes
Maven resolve sibling modules (e.g. ``DATECALC-module``) from ~/.m2, which
fails with "Could not find artifact" / "POM ... is missing".  Running from the
aggregator root with ``-pl <module> -am`` builds that module and all upstream
reactor modules instead.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

_NS = {"m": "http://maven.apache.org/POM/4.0.0"}


def find_nearest_pom_dir(path: Path) -> Optional[Path]:
    """Directory containing the nearest ``pom.xml`` walking up from *path*."""
    cur = Path(path).resolve()
    if cur.is_file():
        cur = cur.parent
    for _ in range(64):
        if (cur / "pom.xml").is_file():
            return cur
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return None


def _read_artifact_id(pom_path: Path) -> Optional[str]:
    try:
        root = ET.parse(pom_path).getroot()
        aid = root.findtext("m:artifactId", "", _NS) or root.findtext("artifactId", "")
        s = (aid or "").strip()
        return s or None
    except Exception:
        return None


def is_reactor_aggregator_pom(pom_path: Path) -> bool:
    """True if this POM is a multi-module aggregator (packaging pom + <modules>)."""
    try:
        root = ET.parse(pom_path).getroot()
        packaging = (
            root.findtext("m:packaging", "", _NS)
            or root.findtext("packaging", "")
            or "jar"
        ).strip()
        modules_el = root.find("m:modules", _NS) or root.find("modules")
        if modules_el is None:
            return False
        mods = modules_el.findall("m:module", _NS) or modules_el.findall("module")
        return bool(mods) and packaging == "pom"
    except Exception:
        return False


def resolve_maven_reactor_invocation(project_path: Path) -> Tuple[Path, List[str]]:
    """
    Return ``(maven_cwd, extra_maven_args)`` for compile / classpath commands.

    * If *project_path* resolves to the **aggregator** root → ``(root, [])``.
    * If it resolves to a **child module** under an aggregator →
      ``(aggregator_root, ["-pl", "<artifactId>", "-am"])``.
    * Otherwise → ``(pom_dir, [])`` for a standalone module.
    """
    pom_dir = find_nearest_pom_dir(Path(project_path))
    if pom_dir is None:
        return Path(project_path).resolve(), []

    pom = pom_dir / "pom.xml"
    if is_reactor_aggregator_pom(pom):
        return pom_dir, []

    parent = pom_dir.parent
    parent_pom = parent / "pom.xml"
    if parent_pom.is_file() and is_reactor_aggregator_pom(parent_pom):
        aid = _read_artifact_id(pom)
        if aid:
            logger.info(
                "[MavenReactor] Child module build: cwd=%s args=-pl %s -am (from %s)",
                parent,
                aid,
                pom_dir,
            )
            return parent, ["-pl", aid, "-am"]

    return pom_dir, []


def classpath_build_maven_args(
    reactor_root: Path,
    current_program_module: Optional[str] = None,
) -> List[str]:
    """
    Extra Maven args for ``dependency:build-classpath`` on an **aggregator** POM.

    When *current_program_module* is provided (e.g. ``"DATEDAYS-module"``),
    uses ``-pl <module> -am`` so Maven transitively resolves all upstream
    dependencies (shared-module + any sibling program modules declared in
    the module's POM).  This is critical for cross-program CALL dependencies.

    When *current_program_module* is ``None``, falls back to picking the
    first concrete leaf module (legacy behaviour).
    """
    pom = reactor_root / "pom.xml"
    if not pom.is_file() or not is_reactor_aggregator_pom(pom):
        return []

    # Preferred path: use the caller-specified module
    if current_program_module:
        mod_pom = reactor_root / current_program_module / "pom.xml"
        if mod_pom.is_file():
            logger.info(
                "[MavenReactor] Aggregator classpath: -pl %s -am (reactor=%s)",
                current_program_module,
                reactor_root,
            )
            return ["-pl", current_program_module, "-am"]

    # Fallback: pick a concrete leaf project — prefer program modules
    # over shared-module, because shared-module has no compile
    # dependencies and its classpath is useless for resolving sibling
    # module types.
    try:
        root = ET.parse(pom).getroot()
        modules_el = root.find("m:modules", _NS) or root.find("modules")
        if modules_el is None:
            return []
        names = [
            (m.text or "").strip()
            for m in (
                modules_el.findall("m:module", _NS)
                or modules_el.findall("module")
            )
            if m.text and m.text.strip()
        ]
    except Exception:
        return []

    def _packaging_of(mod_name: str) -> str:
        cp = reactor_root / mod_name / "pom.xml"
        if not cp.is_file():
            return "jar"
        try:
            r = ET.parse(cp).getroot()
            return (
                r.findtext("m:packaging", "", _NS)
                or r.findtext("packaging", "")
                or "jar"
            ).strip()
        except Exception:
            return "jar"

    # Prefer program modules (they have richer dependency trees)
    for name in names:
        if (
            name.endswith("-module")
            and name != "shared-module"
            and _packaging_of(name) != "pom"
            and (reactor_root / name / "pom.xml").is_file()
        ):
            logger.info(
                "[MavenReactor] Aggregator classpath: -pl %s -am (reactor=%s, fallback-program)",
                name,
                reactor_root,
            )
            return ["-pl", name, "-am"]

    # Last resort: any module
    for name in names:
        if name.endswith("-module") and _packaging_of(name) != "pom":
            logger.info(
                "[MavenReactor] Aggregator classpath: -pl %s -am (reactor=%s, fallback)",
                name,
                reactor_root,
            )
            return ["-pl", name, "-am"]

    if names:
        logger.info(
            "[MavenReactor] Aggregator classpath: -pl %s -am (reactor=%s, fallback)",
            names[0],
            reactor_root,
        )
        return ["-pl", names[0], "-am"]
    return []
