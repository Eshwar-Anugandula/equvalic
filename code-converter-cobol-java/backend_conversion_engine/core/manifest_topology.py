"""
Manifest + IR topology helpers.

Single canonical manifest: enriched_manifest.json (see manifest_loader).
Topology enum: classic multi-module vs consolidated per-program modules.
Spring JPA scan roots are derived from manifest class rows + group_id.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

MavenTopology = str  # "classic" | "consolidated"


def effective_maven_topology(
    manifest: Dict[str, Any],
    consolidated_program_name: Optional[str],
) -> MavenTopology:
    """
    Effective topology for this conversion run.

    Consolidated wave output always wins when ``consolidated_program_name`` is set.
    Otherwise honor optional ``manifest['conversion_contract']['maven_topology']``.
    """
    if consolidated_program_name:
        return "consolidated"
    cc = manifest.get("conversion_contract") or {}
    v = cc.get("maven_topology")
    if v in ("classic", "consolidated"):
        return v
    return "classic"


def _classes(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = manifest.get("classes")
    return raw if isinstance(raw, list) else []


def derive_scan_base_packages(
    manifest: Dict[str, Any],
    group_id: str,
    consolidated_program_name: Optional[str],
) -> List[str]:
    """
    Distinct Spring ``scanBasePackages`` entries for ``@SpringBootApplication``.

    Includes ``{group_id}.main`` and every manifest ``package`` for classes that
    belong to this conversion slice (consolidated program vs full classic repo).
    Falls back to standard util/shared roots under ``group_id`` when the manifest
    omits packages.
    """
    seen: Dict[str, None] = {}
    out: List[str] = []

    def add(p: str) -> None:
        p = (p or "").strip()
        if p and p not in seen:
            seen[p] = None
            out.append(p)

    add(f"{group_id}.main")

    prog_upper = (consolidated_program_name or "").strip().upper()
    for c in _classes(manifest):
        pkg = (c.get("package") or "").strip()
        if not pkg:
            continue
        mod = (c.get("module") or "").strip()
        mf = (c.get("mapped_from") or "").strip().upper()
        if prog_upper:
            if mod == "shared-module":
                add(pkg)
            elif mf == prog_upper or mod in ("util-module", "main-module"):
                add(pkg)
        else:
            if mod in ("shared-module", "util-module", "main-module"):
                add(pkg)

    # Ensure canonical generated roots exist when the manifest still carries
    # legacy shared packages such as ``com.company.shared.model``.
    add(f"{group_id}.util.service")
    add(f"{group_id}.shared")
    add(f"{group_id}.shared.model")
    add(f"{group_id}.shared.repository")
    # Shared-module Spring beans (e.g. CICS helpers) and legacy ``.services`` package
    add(f"{group_id}.shared.service")
    add(f"{group_id}.services")
    return out


def derive_jpa_scan_packages(
    manifest: Dict[str, Any],
    group_id: str,
    consolidated_program_name: Optional[str],
) -> Tuple[List[str], List[str]]:
    """
    Return (entity_scan_packages, repository_scan_packages) for @EntityScan /
    @EnableJpaRepositories. Multiple packages supported when manifest lists them.
    """
    entity: Dict[str, None] = {}
    repo: Dict[str, None] = {}
    prog_upper = (consolidated_program_name or "").strip().upper()

    for c in _classes(manifest):
        pkg = (c.get("package") or "").strip()
        if not pkg:
            continue
        ctype = (c.get("type") or "").upper()
        mod = (c.get("module") or "").strip()
        mf = (c.get("mapped_from") or "").strip().upper()

        if prog_upper:
            if mod != "shared-module" and mf != prog_upper:
                if ctype not in ("DOMAIN", "REPOSITORY"):
                    continue
        if ctype == "DOMAIN":
            entity[pkg] = None
        elif ctype == "REPOSITORY":
            repo[pkg] = None

    # Always include the canonical generated shared-module JPA roots. The
    # manifest can legitimately contain ``com.company.shared.model`` for
    # copybook/DTO classes, while generated JPA entities live under
    # ``{group_id}.shared.model`` and repositories under
    # ``{group_id}.shared.repository``.
    entity.setdefault(f"{group_id}.shared.model", None)
    repo.setdefault(f"{group_id}.shared.repository", None)

    entity_list = list(entity.keys())
    repo_list = list(repo.keys())

    return entity_list, repo_list
