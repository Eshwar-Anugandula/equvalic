"""
System-Level Dependency Graph Builder

Builds a unified dependency graph across ALL COBOL programs in a repository,
enabling:
  - Topological conversion ordering (leaf programs first)
  - Shared copybook/data structure deduplication
  - Cross-program interface contract generation
  - Impact analysis for incremental conversion

Unlike the per-program DependencyGraph in ir_conversion.py, this operates
at the repository level BEFORE individual conversions begin.
"""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from utils.path_utils import safe_mkdir, safe_open, safe_write_text

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

class ProgramType(str, Enum):
    BATCH = "batch"
    CICS_ONLINE = "cics_online"
    CALLED_SUBPROGRAM = "called_subprogram"
    UNKNOWN = "unknown"


class EdgeType(str, Enum):
    CALLS = "calls"                  # CALL 'PROGB' USING ...
    COPYBOOK = "copybook"            # COPY MYCOPY
    DB2_TABLE = "db2_table"          # EXEC SQL ... FROM TABLE ...
    FILE_IO = "file_io"             # SELECT ... ASSIGN TO ...
    CICS_LINK = "cics_link"         # EXEC CICS LINK PROGRAM('X')
    CICS_XCTL = "cics_xctl"        # EXEC CICS XCTL PROGRAM('X')
    CICS_START = "cics_start"       # EXEC CICS START TRANSID('X')


@dataclass
class ProgramNode:
    """Represents a single COBOL program in the system graph."""
    name: str
    source_path: str
    program_type: ProgramType = ProgramType.UNKNOWN
    copybooks: List[str] = field(default_factory=list)
    called_programs: List[str] = field(default_factory=list)
    db2_tables: List[str] = field(default_factory=list)
    files_accessed: List[str] = field(default_factory=list)
    cics_linked_programs: List[str] = field(default_factory=list)
    cics_xctl_programs: List[str] = field(default_factory=list)
    cics_transactions: List[str] = field(default_factory=list)
    linkage_section_fields: List[Dict[str, str]] = field(default_factory=list)
    working_storage_groups: List[str] = field(default_factory=list)

    def all_outgoing_programs(self) -> List[str]:
        """All programs this program depends on (calls/links/xctls)."""
        seen: Set[str] = set()
        result: List[str] = []
        for prog in (
            self.called_programs
            + self.cics_linked_programs
            + self.cics_xctl_programs
        ):
            if prog not in seen:
                seen.add(prog)
                result.append(prog)
        return result

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "source_path": self.source_path,
            "program_type": self.program_type.value,
            "copybooks": self.copybooks,
            "called_programs": self.called_programs,
            "db2_tables": self.db2_tables,
            "files_accessed": self.files_accessed,
            "cics_linked_programs": self.cics_linked_programs,
            "cics_xctl_programs": self.cics_xctl_programs,
            "cics_transactions": self.cics_transactions,
            "linkage_section_fields": self.linkage_section_fields,
            "working_storage_groups": self.working_storage_groups,
        }


@dataclass
class DependencyEdge:
    """A directed edge in the system dependency graph."""
    source: str          # Source program name
    target: str          # Target program/copybook/table name
    edge_type: EdgeType
    metadata: Dict[str, Any] = field(default_factory=dict)
    # e.g. for CALL: {"using_args": ["WS-RECORD", "WS-RETURN-CODE"]}
    # e.g. for DB2:  {"operation": "SELECT", "columns": [...]}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "edge_type": self.edge_type.value,
            "metadata": self.metadata,
        }


@dataclass
class SharedArtifact:
    """A copybook or data structure shared across multiple programs."""
    name: str
    artifact_type: str  # "copybook", "db2_table", "file"
    used_by: List[str] = field(default_factory=list)
    fields: List[Dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "artifact_type": self.artifact_type,
            "used_by": self.used_by,
            "fields": self.fields,
        }


@dataclass
class ConversionOrder:
    """Topologically sorted conversion plan."""
    layers: List[List[str]]  # Each layer can be converted in parallel
    external_programs: List[str]  # Referenced but not in repository
    circular_dependencies: List[List[str]]  # Cycles that need special handling

    def to_dict(self) -> Dict[str, Any]:
        return {
            "layers": self.layers,
            "total_layers": len(self.layers),
            "external_programs": self.external_programs,
            "circular_dependencies": self.circular_dependencies,
        }


@dataclass
class SystemDependencyGraph:
    """
    The unified, repository-wide dependency graph.

    This is the top-level artifact produced by the SystemGraphBuilder.
    It contains all programs, edges, shared artifacts, and the
    recommended conversion order.
    """
    programs: Dict[str, ProgramNode] = field(default_factory=dict)
    edges: List[DependencyEdge] = field(default_factory=list)
    shared_artifacts: Dict[str, SharedArtifact] = field(default_factory=dict)
    conversion_order: Optional[ConversionOrder] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    # --- Query helpers ---

    def get_callers_of(self, program_name: str) -> List[str]:
        """Which programs CALL/LINK/XCTL to *program_name*?"""
        callers = []
        call_types = {EdgeType.CALLS, EdgeType.CICS_LINK, EdgeType.CICS_XCTL}
        for edge in self.edges:
            if edge.target == program_name and edge.edge_type in call_types:
                callers.append(edge.source)
        return callers

    def get_callees_of(self, program_name: str) -> List[str]:
        """Which programs does *program_name* call?"""
        callees = []
        call_types = {EdgeType.CALLS, EdgeType.CICS_LINK, EdgeType.CICS_XCTL}
        for edge in self.edges:
            if edge.source == program_name and edge.edge_type in call_types:
                callees.append(edge.target)
        return callees

    def get_programs_sharing_copybook(self, copybook_name: str) -> List[str]:
        """Which programs COPY the same copybook?"""
        artifact = self.shared_artifacts.get(copybook_name)
        return artifact.used_by if artifact else []

    def get_programs_sharing_table(self, table_name: str) -> List[str]:
        """Which programs access the same DB2 table?"""
        artifact = self.shared_artifacts.get(table_name)
        return artifact.used_by if artifact else []

    def get_impact_set(self, program_name: str) -> Set[str]:
        """
        If *program_name* changes, which other programs are affected?
        (Transitive callers + programs sharing the same copybooks/tables.)
        """
        affected: Set[str] = set()
        queue: deque[str] = deque([program_name])
        while queue:
            current = queue.popleft()
            for caller in self.get_callers_of(current):
                if caller not in affected:
                    affected.add(caller)
                    queue.append(caller)
        # Also add programs sharing copybooks
        node = self.programs.get(program_name)
        if node:
            for cb in node.copybooks:
                for user in self.get_programs_sharing_copybook(cb):
                    affected.add(user)
        affected.discard(program_name)
        return affected

    def to_dict(self) -> Dict[str, Any]:
        return {
            "programs": {k: v.to_dict() for k, v in self.programs.items()},
            "edges": [e.to_dict() for e in self.edges],
            "shared_artifacts": {k: v.to_dict() for k, v in self.shared_artifacts.items()},
            "conversion_order": self.conversion_order.to_dict() if self.conversion_order else None,
            "metadata": self.metadata,
            "summary": {
                "total_programs": len(self.programs),
                "total_edges": len(self.edges),
                "total_shared_artifacts": len(self.shared_artifacts),
                "external_programs": (
                    len(self.conversion_order.external_programs)
                    if self.conversion_order else 0
                ),
                "circular_dependencies": (
                    len(self.conversion_order.circular_dependencies)
                    if self.conversion_order else 0
                ),
            },
        }

    def save(self, path: Path) -> None:
        """Persist the system graph as JSON."""
        path = Path(path)
        safe_mkdir(path.parent)
        with safe_open(path, "w") as fh:
            json.dump(self.to_dict(), fh, indent=2, default=str)
        logger.info("Saved system dependency graph to %s", path)

    @classmethod
    def load(cls, path: Path) -> Optional["SystemDependencyGraph"]:
        """Load a previously saved system graph."""
        path = Path(path)
        if not path.exists():
            return None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            graph = cls()
            for name, pdata in data.get("programs", {}).items():
                graph.programs[name] = ProgramNode(
                    name=pdata["name"],
                    source_path=pdata["source_path"],
                    program_type=ProgramType(pdata.get("program_type", "unknown")),
                    copybooks=pdata.get("copybooks", []),
                    called_programs=pdata.get("called_programs", []),
                    db2_tables=pdata.get("db2_tables", []),
                    files_accessed=pdata.get("files_accessed", []),
                    cics_linked_programs=pdata.get("cics_linked_programs", []),
                    cics_xctl_programs=pdata.get("cics_xctl_programs", []),
                    cics_transactions=pdata.get("cics_transactions", []),
                    linkage_section_fields=pdata.get("linkage_section_fields", []),
                    working_storage_groups=pdata.get("working_storage_groups", []),
                )
            for edata in data.get("edges", []):
                graph.edges.append(DependencyEdge(
                    source=edata["source"],
                    target=edata["target"],
                    edge_type=EdgeType(edata["edge_type"]),
                    metadata=edata.get("metadata", {}),
                ))
            for aname, adata in data.get("shared_artifacts", {}).items():
                graph.shared_artifacts[aname] = SharedArtifact(
                    name=adata["name"],
                    artifact_type=adata["artifact_type"],
                    used_by=adata.get("used_by", []),
                    fields=adata.get("fields", []),
                )
            graph.metadata = data.get("metadata", {})
            return graph
        except Exception as exc:
            logger.error("Failed to load system graph from %s: %s", path, exc)
            return None


# ---------------------------------------------------------------------------
# Builder: Lightweight COBOL Source Scanner
# ---------------------------------------------------------------------------

# Regex patterns for lightweight COBOL source scanning.
# These are intentionally simple — we don't need a full parse, just enough
# to extract cross-program relationships from raw source.

_RE_PROGRAM_ID = re.compile(
    r"PROGRAM-ID\.\s+([A-Za-z0-9_-]+)", re.IGNORECASE
)
_RE_CALL = re.compile(
    r"CALL\s+['\"]([A-Za-z0-9_-]+)['\"]", re.IGNORECASE
)
_RE_CALL_USING = re.compile(
    r"CALL\s+['\"]([A-Za-z0-9_-]+)['\"]\s+USING\s+(.*?)(?:\.|$)",
    re.IGNORECASE | re.DOTALL,
)
_RE_COPY = re.compile(
    r"COPY\s+([A-Za-z0-9_-]+)", re.IGNORECASE
)
_RE_EXEC_SQL_TABLE = re.compile(
    r"EXEC\s+SQL.*?(?:FROM|INTO|UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+([A-Za-z0-9_.]+)",
    re.IGNORECASE | re.DOTALL,
)
_RE_SELECT_ASSIGN = re.compile(
    r"SELECT\s+([A-Za-z0-9_-]+)\s+ASSIGN\s+TO\s+([A-Za-z0-9_'-]+)",
    re.IGNORECASE,
)
_RE_CICS_LINK = re.compile(
    r"EXEC\s+CICS\s+LINK\s+PROGRAM\s*\(\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*\)",
    re.IGNORECASE | re.DOTALL,
)
_RE_CICS_XCTL = re.compile(
    r"EXEC\s+CICS\s+XCTL\s+PROGRAM\s*\(\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*\)",
    re.IGNORECASE | re.DOTALL,
)
_RE_CICS_START = re.compile(
    r"EXEC\s+CICS\s+START\s+TRANSID\s*\(\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*\)",
    re.IGNORECASE | re.DOTALL,
)
_RE_LINKAGE_FIELD = re.compile(
    r"^\s*(\d{2})\s+([A-Za-z0-9_-]+)\s+PIC\s+(.+?)\.",
    re.IGNORECASE | re.MULTILINE,
)


class SystemGraphBuilder:
    """
    Scans a COBOL repository and builds a SystemDependencyGraph.

    Usage:
        builder = SystemGraphBuilder()
        graph = builder.build_from_repository(Path("/path/to/cobol/repo"))
        graph.save(Path("output/system_dependency_graph.json"))

    The scan is lightweight — it reads raw COBOL source with regex, not
    a full AST parse. This is intentional: the system graph needs to be
    built FAST before any conversion starts, and regex is sufficient for
    extracting cross-program relationships.
    """

    COBOL_EXTENSIONS = {".cbl", ".cob", ".cpy", ".CBL", ".COB", ".CPY"}

    def __init__(self, exclude_patterns: Optional[List[str]] = None):
        self.exclude_patterns = exclude_patterns or ["copybook", "copy", "cpy"]

    def build_from_repository(
        self,
        repo_path: Path,
        *,
        include_copybooks: bool = True,
    ) -> SystemDependencyGraph:
        """
        Scan all COBOL files in *repo_path* and build the system graph.

        Args:
            repo_path: Root of the COBOL repository.
            include_copybooks: If True, also scan .cpy files for field info.

        Returns:
            A fully populated SystemDependencyGraph.
        """
        repo_path = Path(repo_path)
        graph = SystemDependencyGraph()
        graph.metadata["repo_path"] = str(repo_path)

        # Phase 1: Discover all COBOL source files
        cobol_files = self._discover_files(repo_path)
        logger.info(
            "System graph scan: found %d COBOL files in %s",
            len(cobol_files), repo_path,
        )

        # Phase 2: Extract per-program metadata via lightweight scan
        for file_path in cobol_files:
            try:
                node = self._scan_single_file(file_path)
                if node:
                    graph.programs[node.name] = node
            except Exception as exc:
                logger.warning("Failed to scan %s: %s", file_path, exc)

        # Phase 3: Build edges from program metadata
        self._build_edges(graph)

        # Phase 4: Identify shared artifacts (copybooks, tables, files)
        self._build_shared_artifacts(graph)

        # Phase 5: Compute conversion order (topological sort)
        graph.conversion_order = self._compute_conversion_order(graph)

        graph.metadata["total_programs"] = len(graph.programs)
        graph.metadata["total_edges"] = len(graph.edges)

        logger.info(
            "System graph built: %d programs, %d edges, %d shared artifacts, "
            "%d conversion layers, %d external programs, %d circular deps",
            len(graph.programs),
            len(graph.edges),
            len(graph.shared_artifacts),
            len(graph.conversion_order.layers),
            len(graph.conversion_order.external_programs),
            len(graph.conversion_order.circular_dependencies),
        )

        return graph

    # ------------------------------------------------------------------
    # Phase 1: File discovery
    # ------------------------------------------------------------------

    def _discover_files(self, repo_path: Path) -> List[Path]:
        """Find all COBOL source files, excluding copybook directories."""
        files: List[Path] = []
        for ext in self.COBOL_EXTENSIONS:
            for fp in repo_path.rglob(f"*{ext}"):
                # Skip excluded directories
                parts_lower = [p.lower() for p in fp.parts]
                if any(excl in parts_lower for excl in self.exclude_patterns):
                    continue
                files.append(fp)
        # Deduplicate (case-insensitive on Windows)
        seen: Set[str] = set()
        unique: List[Path] = []
        for fp in files:
            key = str(fp).lower()
            if key not in seen:
                seen.add(key)
                unique.append(fp)
        return sorted(unique)

    # ------------------------------------------------------------------
    # Phase 2: Lightweight per-file scan
    # ------------------------------------------------------------------

    def _scan_single_file(self, file_path: Path) -> Optional[ProgramNode]:
        """Extract cross-program metadata from a single COBOL source file."""
        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            logger.warning("Cannot read %s: %s", file_path, exc)
            return None

        # Program name
        m = _RE_PROGRAM_ID.search(source)
        program_name = m.group(1).upper() if m else file_path.stem.upper()

        node = ProgramNode(
            name=program_name,
            source_path=str(file_path),
        )

        # CALL targets
        for m in _RE_CALL.finditer(source):
            target = m.group(1).upper()
            if target not in node.called_programs:
                node.called_programs.append(target)

        # CALL ... USING (extract argument names for interface contracts)
        for m in _RE_CALL_USING.finditer(source):
            target = m.group(1).upper()
            using_raw = m.group(2).strip()
            args = [a.strip() for a in re.split(r"[\s,]+", using_raw) if a.strip()]
            # Store for later interface contract generation
            if args:
                node.working_storage_groups.append(
                    f"CALL_{target}_USING:{','.join(args)}"
                )

        # COPY statements
        for m in _RE_COPY.finditer(source):
            cb = m.group(1).upper()
            if cb not in node.copybooks:
                node.copybooks.append(cb)

        # DB2 tables
        for m in _RE_EXEC_SQL_TABLE.finditer(source):
            table = m.group(1).upper()
            if table not in node.db2_tables:
                node.db2_tables.append(table)

        # File I/O (SELECT ... ASSIGN TO)
        for m in _RE_SELECT_ASSIGN.finditer(source):
            file_name = m.group(1).upper()
            if file_name not in node.files_accessed:
                node.files_accessed.append(file_name)

        # CICS LINK
        for m in _RE_CICS_LINK.finditer(source):
            target = m.group(1).upper()
            if target not in node.cics_linked_programs:
                node.cics_linked_programs.append(target)

        # CICS XCTL
        for m in _RE_CICS_XCTL.finditer(source):
            target = m.group(1).upper()
            if target not in node.cics_xctl_programs:
                node.cics_xctl_programs.append(target)

        # CICS START TRANSID
        for m in _RE_CICS_START.finditer(source):
            txn = m.group(1).upper()
            if txn not in node.cics_transactions:
                node.cics_transactions.append(txn)

        # LINKAGE SECTION fields (for interface contract generation)
        in_linkage = False
        for line in source.splitlines():
            stripped = line.strip().upper()
            if "LINKAGE SECTION" in stripped:
                in_linkage = True
                continue
            if in_linkage and stripped.startswith("PROCEDURE DIVISION"):
                break
            if in_linkage:
                lm = _RE_LINKAGE_FIELD.match(line)
                if lm:
                    node.linkage_section_fields.append({
                        "level": lm.group(1),
                        "name": lm.group(2).upper(),
                        "pic": lm.group(3).strip(),
                    })

        # Classify program type
        node.program_type = self._classify_program(node, source)

        return node

    def _classify_program(
        self, node: ProgramNode, source: str
    ) -> ProgramType:
        """Heuristic classification of program type."""
        source_upper = source.upper()
        if "EXEC CICS" in source_upper:
            return ProgramType.CICS_ONLINE
        if node.linkage_section_fields:
            # Has LINKAGE SECTION -> likely a called subprogram
            return ProgramType.CALLED_SUBPROGRAM
        return ProgramType.BATCH

    # ------------------------------------------------------------------
    # Phase 3: Build edges
    # ------------------------------------------------------------------

    def _build_edges(self, graph: SystemDependencyGraph) -> None:
        """Create DependencyEdge objects from program metadata."""
        for name, node in graph.programs.items():
            # CALL edges
            for target in node.called_programs:
                graph.edges.append(DependencyEdge(
                    source=name, target=target, edge_type=EdgeType.CALLS,
                ))

            # Copybook edges
            for cb in node.copybooks:
                graph.edges.append(DependencyEdge(
                    source=name, target=cb, edge_type=EdgeType.COPYBOOK,
                ))

            # DB2 table edges
            for table in node.db2_tables:
                graph.edges.append(DependencyEdge(
                    source=name, target=table, edge_type=EdgeType.DB2_TABLE,
                ))

            # File I/O edges
            for f in node.files_accessed:
                graph.edges.append(DependencyEdge(
                    source=name, target=f, edge_type=EdgeType.FILE_IO,
                ))

            # CICS edges
            for target in node.cics_linked_programs:
                graph.edges.append(DependencyEdge(
                    source=name, target=target, edge_type=EdgeType.CICS_LINK,
                ))
            for target in node.cics_xctl_programs:
                graph.edges.append(DependencyEdge(
                    source=name, target=target, edge_type=EdgeType.CICS_XCTL,
                ))
            for txn in node.cics_transactions:
                graph.edges.append(DependencyEdge(
                    source=name, target=txn, edge_type=EdgeType.CICS_START,
                ))

    # ------------------------------------------------------------------
    # Phase 4: Shared artifacts
    # ------------------------------------------------------------------

    def _build_shared_artifacts(self, graph: SystemDependencyGraph) -> None:
        """Identify copybooks, tables, and files used by multiple programs."""
        # Copybooks
        cb_users: Dict[str, List[str]] = defaultdict(list)
        for name, node in graph.programs.items():
            for cb in node.copybooks:
                cb_users[cb].append(name)
        for cb, users in cb_users.items():
            graph.shared_artifacts[cb] = SharedArtifact(
                name=cb, artifact_type="copybook", used_by=users,
            )

        # DB2 tables
        table_users: Dict[str, List[str]] = defaultdict(list)
        for name, node in graph.programs.items():
            for table in node.db2_tables:
                table_users[table].append(name)
        for table, users in table_users.items():
            graph.shared_artifacts[table] = SharedArtifact(
                name=table, artifact_type="db2_table", used_by=users,
            )

        # Files
        file_users: Dict[str, List[str]] = defaultdict(list)
        for name, node in graph.programs.items():
            for f in node.files_accessed:
                file_users[f].append(name)
        for f, users in file_users.items():
            graph.shared_artifacts[f] = SharedArtifact(
                name=f, artifact_type="file", used_by=users,
            )

    # ------------------------------------------------------------------
    # Phase 5: Topological sort for conversion ordering
    # ------------------------------------------------------------------

    def _compute_conversion_order(
        self, graph: SystemDependencyGraph
    ) -> ConversionOrder:
        """
        Compute a layered topological sort of programs.

        Layer 0 = leaf programs (no outgoing CALL/LINK/XCTL to in-repo programs)
        Layer 1 = programs that only call Layer 0 programs
        ...and so on.

        Programs in the same layer can be converted in parallel.
        External programs (referenced but not in repo) are listed separately.
        Circular dependencies are detected and reported.
        """
        program_names = set(graph.programs.keys())

        # Build adjacency: only program-to-program edges within the repo
        adj: Dict[str, Set[str]] = defaultdict(set)
        in_degree: Dict[str, int] = {name: 0 for name in program_names}
        external: Set[str] = set()

        for name, node in graph.programs.items():
            for target in node.all_outgoing_programs():
                if target in program_names:
                    adj[name].add(target)
                    in_degree.setdefault(target, 0)
                else:
                    external.add(target)

        # Reverse adjacency for in-degree calculation
        # We want: if A calls B, then A depends on B, so B should be
        # converted first. In topological terms, edge B -> A (B before A).
        reverse_adj: Dict[str, Set[str]] = defaultdict(set)
        reverse_in_degree: Dict[str, int] = {name: 0 for name in program_names}

        for caller, callees in adj.items():
            for callee in callees:
                reverse_adj[callee].add(caller)
                reverse_in_degree[caller] += 1

        # Kahn's algorithm with layers
        layers: List[List[str]] = []
        remaining = set(program_names)

        queue: deque[str] = deque()
        for name in program_names:
            if reverse_in_degree[name] == 0:
                queue.append(name)

        while queue:
            layer: List[str] = []
            next_queue: deque[str] = deque()

            while queue:
                node_name = queue.popleft()
                layer.append(node_name)
                remaining.discard(node_name)

                for dependent in reverse_adj.get(node_name, set()):
                    reverse_in_degree[dependent] -= 1
                    if reverse_in_degree[dependent] == 0:
                        next_queue.append(dependent)

            if layer:
                layer.sort()  # Deterministic ordering within a layer
                layers.append(layer)
            queue = next_queue

        # Anything left in `remaining` is part of a cycle
        cycles: List[List[str]] = []
        if remaining:
            cycles = self._find_cycles(remaining, adj)
            # Add cyclic programs as a final layer (they need special handling)
            layers.append(sorted(remaining))

        return ConversionOrder(
            layers=layers,
            external_programs=sorted(external),
            circular_dependencies=cycles,
        )

    def _find_cycles(
        self,
        nodes: Set[str],
        adj: Dict[str, Set[str]],
    ) -> List[List[str]]:
        """Find all cycles among the given nodes using DFS."""
        cycles: List[List[str]] = []
        visited: Set[str] = set()
        path: List[str] = []
        on_path: Set[str] = set()

        def dfs(node: str) -> None:
            if node in on_path:
                # Found a cycle
                cycle_start = path.index(node)
                cycle = path[cycle_start:] + [node]
                cycles.append(cycle)
                return
            if node in visited or node not in nodes:
                return
            visited.add(node)
            on_path.add(node)
            path.append(node)
            for neighbor in adj.get(node, set()):
                if neighbor in nodes:
                    dfs(neighbor)
            path.pop()
            on_path.discard(node)

        for node in sorted(nodes):
            if node not in visited:
                dfs(node)

        return cycles


# ---------------------------------------------------------------------------
# Interface Contract Generator
# ---------------------------------------------------------------------------

class InterfaceContractGenerator:
    """
    Given a SystemDependencyGraph, generates Java interface contracts
    for cross-program CALL boundaries.

    When Program A does `CALL 'PROGB' USING WS-RECORD WS-RETURN-CODE`,
    this generates a Java interface that Program A can compile against
    even if Program B hasn't been converted yet.
    """

    def generate_contracts(
        self,
        graph: SystemDependencyGraph,
        output_dir: Path,
    ) -> Dict[str, Path]:
        """
        Generate Java interface stubs for all cross-program call boundaries.

        Returns a mapping of program_name -> generated interface path.
        """
        output_dir = Path(output_dir)
        safe_mkdir(output_dir)
        contracts: Dict[str, Path] = {}

        # Find all programs that are CALL targets
        call_targets: Dict[str, List[DependencyEdge]] = defaultdict(list)
        for edge in graph.edges:
            if edge.edge_type in (EdgeType.CALLS, EdgeType.CICS_LINK):
                call_targets[edge.target].append(edge)

        for target_name, incoming_edges in call_targets.items():
            target_node = graph.programs.get(target_name)

            # Build interface from LINKAGE SECTION if available
            linkage_fields = (
                target_node.linkage_section_fields if target_node else []
            )

            interface_code = self._generate_interface(
                target_name, linkage_fields, incoming_edges,
            )

            java_name = self._to_java_class_name(target_name)
            interface_path = output_dir / f"{java_name}Interface.java"
            safe_write_text(interface_path, interface_code)
            contracts[target_name] = interface_path

            logger.info(
                "Generated interface contract for %s -> %s",
                target_name, interface_path,
            )

        return contracts

    def _generate_interface(
        self,
        program_name: str,
        linkage_fields: List[Dict[str, str]],
        incoming_edges: List[DependencyEdge],
    ) -> str:
        """Generate a Java interface for a called subprogram."""
        java_name = self._to_java_class_name(program_name)
        lines = [
            f"/**",
            f" * Interface contract for COBOL program {program_name}.",
            f" * Auto-generated by SystemDependencyGraph.",
            f" *",
            f" * Called by: {', '.join(sorted(set(e.source for e in incoming_edges)))}",
            f" */",
            f"public interface {java_name}Interface {{",
            f"",
        ]

        if linkage_fields:
            # Generate method signature from LINKAGE SECTION
            params = []
            for field_info in linkage_fields:
                level = field_info.get("level", "01")
                if level in ("01", "1"):
                    java_type = self._pic_to_java_type(field_info.get("pic", ""))
                    param_name = self._to_java_field_name(field_info["name"])
                    params.append(f"{java_type} {param_name}")

            param_str = ", ".join(params) if params else ""
            lines.append(f"    void execute({param_str});")
        else:
            # No LINKAGE SECTION info — generate a generic interface
            lines.append(f"    void execute();")

        lines.extend(["", "}"])
        return "\n".join(lines)

    def _to_java_class_name(self, cobol_name: str) -> str:
        """Convert COBOL program name to Java class name."""
        parts = cobol_name.replace("_", "-").split("-")
        return "".join(p.capitalize() for p in parts)

    def _to_java_field_name(self, cobol_name: str) -> str:
        """Convert COBOL field name to Java camelCase."""
        parts = cobol_name.lower().replace("_", "-").split("-")
        return parts[0] + "".join(p.capitalize() for p in parts[1:])

    def _pic_to_java_type(self, pic: str) -> str:
        """Map a PIC clause to a Java type (best-effort)."""
        pic_upper = pic.upper().strip()
        if not pic_upper:
            return "Object"
        if "V" in pic_upper or "." in pic_upper:
            return "java.math.BigDecimal"
        if pic_upper.startswith("9") or pic_upper.startswith("S9"):
            # Count digits
            digits = pic_upper.count("9")
            if digits <= 4:
                return "short"
            if digits <= 9:
                return "int"
            return "long"
        if pic_upper.startswith("X"):
            return "String"
        return "Object"
