"""
Maven inter-module dependency validator (post-Gate A, pre-Gate D).

Validates that:
1. Parent POM <modules> list matches actual directories on disk.
2. Child POM <dependency> entries referencing sibling modules point to modules
   that actually exist in the reactor.
3. Java import statements across modules are backed by POM dependencies
   (module A imports class from module B → A's POM must depend on B).
4. No circular module dependencies exist.

Runs after all code is generated (post-Phase 7) and before Gate C/D so that
POM issues are caught early instead of surfacing as cryptic classpath errors
during `mvn compile`.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from utils.path_utils import safe_write_text

logger = logging.getLogger(__name__)

_NS = {"m": "http://maven.apache.org/POM/4.0.0"}


def _read_pom_group_id(pom_path: Path) -> Optional[str]:
    """Return the declaring ``<groupId>`` from a POM, or None if absent."""
    try:
        tree = ET.parse(pom_path)
        root = tree.getroot()
        gid = root.findtext("m:groupId", "", _NS) or root.findtext("groupId", "")
        g = gid.strip()
        return g or None
    except Exception:
        return None


def _parse_pom_modules(pom_path: Path) -> List[str]:
    """Extract <modules>/<module> entries from a POM file."""
    try:
        tree = ET.parse(pom_path)
        root = tree.getroot()
        modules_el = root.find("m:modules", _NS) or root.find("modules")
        if modules_el is None:
            return []
        return [
            m.text.strip()
            for m in (modules_el.findall("m:module", _NS) or modules_el.findall("module"))
            if m.text and m.text.strip()
        ]
    except Exception as e:
        logger.warning("[MavenValidator] Could not parse %s: %s", pom_path, e)
        return []


def _parse_pom_dependencies(pom_path: Path, group_id: str) -> List[str]:
    """Extract sibling-module artifactIds from a child POM's <dependencies>."""
    try:
        tree = ET.parse(pom_path)
        root = tree.getroot()
        deps_el = root.find("m:dependencies", _NS) or root.find("dependencies")
        if deps_el is None:
            return []
        sibling_deps: List[str] = []
        for dep in deps_el.findall("m:dependency", _NS) or deps_el.findall("dependency"):
            gid = dep.findtext("m:groupId", "", _NS) or dep.findtext("groupId", "")
            aid = dep.findtext("m:artifactId", "", _NS) or dep.findtext("artifactId", "")
            if gid.strip() == group_id and aid.strip():
                sibling_deps.append(aid.strip())
        return sibling_deps
    except Exception as e:
        logger.warning("[MavenValidator] Could not parse deps in %s: %s", pom_path, e)
        return []


def _extract_java_imports(java_file: Path) -> List[str]:
    """Extract import statements from a Java file."""
    try:
        text = java_file.read_text(encoding="utf-8")
        return re.findall(r"^import\s+([\w.]+);", text, re.MULTILINE)
    except Exception:
        return []


def _build_package_to_module_map(project_dir: Path, module_names: List[str]) -> Dict[str, str]:
    """Map Java package prefixes to module names by scanning src/main/java."""
    pkg_to_mod: Dict[str, str] = {}
    for mod_name in module_names:
        java_root = project_dir / mod_name / "src" / "main" / "java"
        if not java_root.is_dir():
            continue
        for java_file in java_root.rglob("*.java"):
            try:
                text = java_file.read_text(encoding="utf-8")
                match = re.search(r"^package\s+([\w.]+);", text, re.MULTILINE)
                if match:
                    pkg = match.group(1)
                    pkg_to_mod.setdefault(pkg, mod_name)
            except Exception:
                pass
    return pkg_to_mod


def _module_has_source(project_dir: Path, module_name: str) -> bool:
    """True if the module directory contains at least one ``.java`` source file.

    A module that has only a POM but no source code has not been converted yet.
    Adding a Maven ``<dependency>`` on such a module causes
    "Could not find artifact" failures because Maven cannot produce a JAR
    from an empty module.
    """
    java_root = project_dir / module_name / "src" / "main" / "java"
    if not java_root.is_dir():
        return False
    return any(java_root.rglob("*.java"))


def _detect_circular_deps(
    module_deps: Dict[str, List[str]],
) -> List[List[str]]:
    """Detect circular dependencies using DFS. Returns list of cycles."""
    cycles: List[List[str]] = []
    visited: Set[str] = set()
    path: List[str] = []
    path_set: Set[str] = set()

    def dfs(node: str) -> None:
        if node in path_set:
            cycle_start = path.index(node)
            cycles.append(path[cycle_start:] + [node])
            return
        if node in visited:
            return
        visited.add(node)
        path.append(node)
        path_set.add(node)
        for dep in module_deps.get(node, []):
            dfs(dep)
        path.pop()
        path_set.discard(node)

    for mod in module_deps:
        if mod not in visited:
            dfs(mod)
    return cycles


def validate_maven_module_dependencies(
    project_dir: Path,
    group_id: str,
    *,
    fix_missing_deps: bool = True,
) -> Dict[str, Any]:
    """Run all inter-module Maven dependency validations.

    Args:
        project_dir: Root of the generated Maven project (contains parent pom.xml).
        group_id: Maven groupId for sibling module detection.
        fix_missing_deps: If True, auto-add missing <dependency> entries to child POMs.

    Returns:
        Report dict with warnings, errors, fixes_applied.
    """
    report: Dict[str, Any] = {
        "warnings": [],
        "errors": [],
        "fixes_applied": [],
        "modules_declared": [],
        "modules_on_disk": [],
        "circular_dependencies": [],
    }

    parent_pom = project_dir / "pom.xml"
    if not parent_pom.is_file():
        report["errors"].append("No parent pom.xml found")
        return report

    # 1. Check parent POM <modules> vs actual directories
    declared_modules = _parse_pom_modules(parent_pom)
    report["modules_declared"] = declared_modules

    actual_dirs = [
        d.name for d in project_dir.iterdir()
        if d.is_dir() and (d / "pom.xml").is_file() and d.name != "target"
    ]
    report["modules_on_disk"] = actual_dirs

    missing_on_disk = set(declared_modules) - set(actual_dirs)
    extra_on_disk = set(actual_dirs) - set(declared_modules)

    for m in missing_on_disk:
        report["errors"].append(
            f"Module '{m}' declared in parent POM but directory does not exist"
        )
    for m in extra_on_disk:
        report["warnings"].append(
            f"Directory '{m}' has pom.xml but is not listed in parent POM <modules>"
        )

    # 2. Check child POM sibling dependencies point to existing modules
    module_deps: Dict[str, List[str]] = {}
    for mod_name in declared_modules:
        child_pom = project_dir / mod_name / "pom.xml"
        if not child_pom.is_file():
            continue
        sibling_deps = _parse_pom_dependencies(child_pom, group_id)
        module_deps[mod_name] = sibling_deps
        for dep_aid in sibling_deps:
            if dep_aid not in declared_modules:
                report["errors"].append(
                    f"Module '{mod_name}' depends on '{dep_aid}' which is not in the reactor"
                )
                # A dependency on a module outside the reactor can never be
                # resolved by Maven (it is not in ~/.m2 either).  Remove it
                # to prevent "Could not find artifact" / "POM is missing"
                # failures.  This covers stale POMs from previous runs where
                # the callee was in scope but has since been excluded.
                if fix_missing_deps:
                    removed = _remove_dependency_from_pom(child_pom, dep_aid)
                    if removed:
                        report["fixes_applied"].append(
                            f"Removed non-reactor dependency '{dep_aid}' from '{mod_name}/pom.xml'"
                        )
                        logger.info(
                            "[MavenValidator] Removed non-reactor dependency '%s' from '%s'",
                            dep_aid, mod_name,
                        )
            elif not _module_has_source(project_dir, dep_aid) and dep_aid != "shared-module":
                # Dependency on an unconverted module — this will cause
                # "Could not find artifact" at compile time.  Remove it.
                report["warnings"].append(
                    f"Module '{mod_name}' depends on '{dep_aid}' which has no source code "
                    f"(not yet converted) — removing to prevent Maven resolution failure"
                )
                if fix_missing_deps:
                    removed = _remove_dependency_from_pom(child_pom, dep_aid)
                    if removed:
                        report["fixes_applied"].append(
                            f"Removed dependency on unconverted '{dep_aid}' from '{mod_name}/pom.xml'"
                        )
                        logger.info(
                            "[MavenValidator] Removed dependency on unconverted '%s' from '%s'",
                            dep_aid, mod_name,
                        )

    # 3. Check Java imports are backed by POM dependencies
    pkg_to_mod = _build_package_to_module_map(project_dir, declared_modules)

    for mod_name in declared_modules:
        java_root = project_dir / mod_name / "src" / "main" / "java"
        if not java_root.is_dir():
            continue
        declared_deps = set(module_deps.get(mod_name, []))
        needed_deps: Set[str] = set()

        for java_file in java_root.rglob("*.java"):
            imports = _extract_java_imports(java_file)
            for imp in imports:
                # Find which module owns this package
                pkg = imp.rsplit(".", 1)[0] if "." in imp else imp
                owner_mod = pkg_to_mod.get(pkg)
                if owner_mod and owner_mod != mod_name and owner_mod not in declared_deps:
                    needed_deps.add(owner_mod)

        for needed in needed_deps:
            # Skip dependencies on modules that have no source code yet.
            # These are callee programs that haven't been converted in this
            # wave.  Adding a POM dependency on them causes Maven
            # "Could not find artifact" failures because Maven cannot
            # produce a JAR from an empty module.  The callee's
            # ProgramContext is in shared-module (always available), and
            # Gate B.2 creates compile stubs for the callee's service class.
            if not _module_has_source(project_dir, needed):
                report["warnings"].append(
                    f"Module '{mod_name}' imports classes from '{needed}' "
                    f"but '{needed}' has no source code (not yet converted) — "
                    f"skipping POM dependency addition"
                )
                logger.info(
                    "[MavenValidator] Skipping dependency %s → %s "
                    "(callee module has no source code)",
                    mod_name, needed,
                )
                continue

            report["warnings"].append(
                f"Module '{mod_name}' imports classes from '{needed}' but POM has no dependency on it"
            )
            if fix_missing_deps:
                fixed = _add_dependency_to_pom(
                    project_dir / mod_name / "pom.xml", group_id, needed,
                )
                if fixed:
                    report["fixes_applied"].append(
                        f"Added <dependency> on '{needed}' to '{mod_name}/pom.xml'"
                    )
                    module_deps.setdefault(mod_name, []).append(needed)

    # 4. Circular dependency detection
    cycles = _detect_circular_deps(module_deps)
    if cycles:
        for cycle in cycles:
            cycle_str = " → ".join(cycle)
            report["errors"].append(f"Circular module dependency: {cycle_str}")
        report["circular_dependencies"] = [" → ".join(c) for c in cycles]

    # Log summary
    if report["errors"]:
        logger.warning(
            "[MavenValidator] %d error(s), %d warning(s), %d fix(es)",
            len(report["errors"]), len(report["warnings"]), len(report["fixes_applied"]),
        )
    elif report["warnings"]:
        logger.info(
            "[MavenValidator] %d warning(s), %d fix(es) — no errors",
            len(report["warnings"]), len(report["fixes_applied"]),
        )
    else:
        logger.info("[MavenValidator] All inter-module dependencies valid")

    return report


def _add_dependency_to_pom(pom_path: Path, group_id: str, artifact_id: str) -> bool:
    """Add a sibling module <dependency> to a child POM. Returns True if modified."""
    try:
        if not pom_path.is_file():
            logger.warning("[MavenValidator] POM file not found: %s", pom_path)
            return False

        text = pom_path.read_text(encoding="utf-8")

        # Check if already present inside a <dependency> block (not in <parent>).
        # A naive whole-file search for <artifactId>X</artifactId> can match
        # the <parent> section.  Instead, look inside <dependencies>…</dependencies>.
        import re as _re
        deps_match = _re.search(
            r"<dependencies>(.*?)</dependencies>", text, _re.DOTALL
        )
        if deps_match:
            deps_section = deps_match.group(1)
            if f"<artifactId>{artifact_id}</artifactId>" in deps_section:
                # Already present — idempotent success (caller must not treat as failure).
                return True

        dep_block = (
            f"\n        <dependency>\n"
            f"            <groupId>{group_id}</groupId>\n"
            f"            <artifactId>{artifact_id}</artifactId>\n"
            f"            <version>${{project.version}}</version>\n"
            f"        </dependency>"
        )

        # Insert before </dependencies>
        if "</dependencies>" in text:
            text = text.replace("</dependencies>", dep_block + "\n    </dependencies>", 1)
            safe_write_text(pom_path, text)
            logger.info("[MavenValidator] Added dependency %s to %s", artifact_id, pom_path.name)
            return True

        # POM has no <dependencies> section — create one before </project>
        if "</project>" in text:
            deps_section = (
                f"\n    <dependencies>"
                f"{dep_block}\n"
                f"    </dependencies>\n"
            )
            text = text.replace("</project>", deps_section + "</project>", 1)
            safe_write_text(pom_path, text)
            logger.info("[MavenValidator] Created <dependencies> and added %s to %s", artifact_id, pom_path.name)
            return True

        return False
    except Exception as e:
        logger.warning("[MavenValidator] Could not add dep to %s: %s", pom_path, e)
        return False


def _remove_dependency_from_pom(pom_path: Path, artifact_id: str) -> bool:
    """Remove a ``<dependency>`` with the given artifactId from a POM file.

    Used when a callee module hasn't been converted yet — keeping the
    dependency causes Maven "Could not find artifact" failures.

    Returns True if the dependency was found and removed.
    """
    if not pom_path.is_file():
        return False
    try:
        text = pom_path.read_text(encoding="utf-8")

        # Quick check — if the artifactId isn't even mentioned, nothing to do
        if f"<artifactId>{artifact_id}</artifactId>" not in text:
            return False

        # Use regex to remove the entire <dependency>…</dependency> block
        # that contains this artifactId.  The block may span multiple lines.
        pattern = (
            r"\s*<dependency>\s*"
            r"(?:(?!</dependency>)[\s\S])*?"
            rf"<artifactId>\s*{re.escape(artifact_id)}\s*</artifactId>"
            r"(?:(?!</dependency>)[\s\S])*?"
            r"\s*</dependency>"
        )
        new_text, count = re.subn(pattern, "", text, count=1)
        if count > 0:
            safe_write_text(pom_path, new_text)
            logger.info(
                "[MavenValidator] Removed dependency '%s' from %s",
                artifact_id, pom_path.name,
            )
            return True
        return False
    except Exception as exc:
        logger.warning(
            "[MavenValidator] Failed to remove dependency '%s' from %s: %s",
            artifact_id, pom_path, exc,
        )
        return False
