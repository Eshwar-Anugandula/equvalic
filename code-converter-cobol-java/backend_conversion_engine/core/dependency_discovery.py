"""
Dependency discovery for recoverable missing artifact paths.

Loads project_dependency_graph.json (local or via Analysis Engine HTTP API),
then resolves a missing batch_<PROGRAM> directory when the graph records an
ir_path or copybook/program relationships.

Used by WavePlanConsumer before marking a program BLOCKED.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class DiscoveryResult:
    """Outcome of resolving a missing program artifact directory."""

    resolved: bool
    alternate_batch_dir: Optional[Path] = None
    message: str = ""
    related_programs: List[str] = field(default_factory=list)
    suggestion: str = ""


def load_local_dependency_graph(artifacts_base: Path) -> Optional[Dict[str, Any]]:
    """Load project_dependency_graph.json next to unified analysis output."""
    candidates = [
        artifacts_base / "analysis" / "analysis" / "project_dependency_graph.json",
        artifacts_base / "analysis" / "project_dependency_graph.json",
        artifacts_base / "project_dependency_graph.json",
    ]
    for path in candidates:
        if path.is_file():
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                logger.info(f"Loaded dependency graph from {path}")
                return data if isinstance(data, dict) else None
            except (OSError, json.JSONDecodeError) as e:
                logger.warning(f"Could not read dependency graph {path}: {e}")
    return None


def fetch_dependency_graph_http(
    base_url: str,
    project_id: str,
    timeout: float = 15.0,
) -> Optional[Dict[str, Any]]:
    """GET /api/v1/cobol/{project_id}/dependency-graph from Analysis Engine."""
    url = base_url.rstrip("/") + f"/api/v1/cobol/{project_id}/dependency-graph"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            if not isinstance(data, dict):
                return None
            if data.get("success") is True and isinstance(data.get("data"), dict):
                return data["data"]
            if "nodes" in data:
                return data
            return None
    except urllib.error.HTTPError as e:
        logger.warning(f"dependency-graph HTTP {e.code} for {url}: {e.reason}")
    except urllib.error.URLError as e:
        logger.warning(f"dependency-graph request failed for {url}: {e}")
    except (json.JSONDecodeError, OSError) as e:
        logger.warning(f"dependency-graph parse error for {url}: {e}")
    return None


def _batch_dir_from_ir_path(ir_path: str, artifacts_base: Path) -> Optional[Path]:
    """Extract batch_<NAME> segment and map under artifacts_base/analysis/."""
    norm = ir_path.replace("\\", "/")
    m = re.search(r"(batch_[^/]+)", norm)
    if not m:
        return None
    batch_seg = m.group(1)
    cand = artifacts_base / "analysis" / batch_seg
    return cand.resolve() if cand.exists() else None


def _find_node(
    graph: Dict[str, Any], program_name: str
) -> Optional[Dict[str, Any]]:
    key = program_name.strip()
    for n in graph.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id", ""))
        if nid.upper() == key.upper():
            return n
    return None


def _copybook_consumers(graph: Dict[str, Any], copybook_id: str) -> List[str]:
    reg = graph.get("copybook_registry") or {}
    if isinstance(reg, dict) and copybook_id in reg:
        entry = reg[copybook_id]
        if isinstance(entry, dict):
            c = entry.get("consumers")
            if isinstance(c, list):
                return [str(x) for x in c]
    node = _find_node(graph, copybook_id)
    if node and node.get("type") == "copybook":
        c = node.get("consumers")
        if isinstance(c, list):
            return [str(x) for x in c]
    return []


def _related_programs_from_edges(graph: Dict[str, Any], name: str) -> List[str]:
    """Programs connected via USES_COPYBOOK / CALL / ORCHESTRATES (best-effort)."""
    related: List[str] = []
    for e in graph.get("edges") or []:
        if not isinstance(e, dict):
            continue
        fr, to = str(e.get("from", "")), str(e.get("to", ""))
        et = str(e.get("type", ""))
        if name.upper() == fr.upper() and to and to.upper() != name.upper():
            related.append(to)
        if name.upper() == to.upper() and fr and fr.upper() != name.upper():
            related.append(fr)
        if et == "USES_COPYBOOK" and fr.upper() == name.upper():
            related.append(to)
    return sorted(set(related))


def resolve_missing_batch_program(
    artifacts_base: Path,
    program_name: str,
    graph: Optional[Dict[str, Any]],
) -> DiscoveryResult:
    """
    When batch_<PROGRAM> is missing on disk, use the graph to find an alternate
    path (from ir_path) or remediation hints (related programs / copybook consumers).
    """
    if not graph:
        return DiscoveryResult(
            resolved=False,
            message="No dependency graph loaded.",
            suggestion=(
                "Ensure project_dependency_graph.json exists under analysis/ "
                "or enable remote discovery (dependency_discovery.analysis_engine_base_url)."
            ),
        )

    node = _find_node(graph, program_name)
    if node:
        ntype = (node.get("type") or "").lower()
        if ntype == "program":
            irp = node.get("ir_path")
            if isinstance(irp, str) and irp.strip():
                alt = _batch_dir_from_ir_path(irp, artifacts_base)
                if alt is not None:
                    return DiscoveryResult(
                        resolved=True,
                        alternate_batch_dir=alt,
                        message=f"Resolved batch directory from graph ir_path → {alt}",
                    )
        if ntype == "copybook":
            consumers = _copybook_consumers(graph, program_name)
            return DiscoveryResult(
                resolved=False,
                related_programs=consumers,
                message=f"Node {program_name!r} is a copybook, not a COBOL program IR root.",
                suggestion=(
                    "Copybooks are inlined at analysis time; conversion uses consumer "
                    f"programs: {', '.join(consumers) if consumers else '(none in graph)'}. "
                    "Re-run analysis if consumers are missing."
                ),
            )

    related = _related_programs_from_edges(graph, program_name)
    if related:
        return DiscoveryResult(
            resolved=False,
            related_programs=related,
            message=f"Graph edges reference related nodes: {related}",
            suggestion=(
                "Artifact directory missing; related programs in graph may need "
                "analysis re-run or artifact sync before conversion."
            ),
        )

    return DiscoveryResult(
        resolved=False,
        message=f"No graph node or edges found for program {program_name!r}.",
        suggestion="Verify program name matches analysis output (batch_<NAME>).",
    )
