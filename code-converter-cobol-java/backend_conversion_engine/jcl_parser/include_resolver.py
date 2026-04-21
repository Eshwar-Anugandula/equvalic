"""
INCLUDE resolver — expands INCLUDE MEMBER= directives inline.

Locates member source from JCLLIB ORDER= paths (searched in declared
order) then default search paths, inserts the member content, updates
line-number mappings, and detects cycles via a visited-member set.

Includes depth-limit enforcement (default 15 levels).

Requirements: 7.1, 7.2, 7.3, 7.4
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from .ast import (
    AstNode,
    JclIf,
    JclInclude,
    JclJcllib,
    ParseWarning,
    SourceLocation,
    TodoMarker,
)

logger = logging.getLogger(__name__)

# Default maximum INCLUDE nesting depth before halting expansion.
DEFAULT_MAX_INCLUDE_DEPTH = 15


# ---------------------------------------------------------------------------
# Parse included member source through the full pipeline
# ---------------------------------------------------------------------------


def _parse_member_source(
    source: str,
    member_name: str,
) -> List[AstNode]:
    """Parse an included member's source through preprocess → parse → transform.

    Returns the list of AST nodes from the parsed source.  Each node's
    ``SourceLocation`` is annotated with the *source_member* so that
    error messages can trace back to the INCLUDE origin.
    """
    from .preprocessor import preprocess
    from .parser import parse_statements
    from .transformer import transform

    preprocess_result = preprocess(source)
    raw_parse_result = parse_statements(preprocess_result)
    nodes, _ = transform(raw_parse_result)

    # Tag every node with the source member name for traceability
    for node in nodes:
        if node.location is not None:
            node.location.source_member = member_name
        elif node.location is None:
            node.location = SourceLocation(
                line=0,
                source_lines=[],
                source_member=member_name,
            )

    return nodes


# ---------------------------------------------------------------------------
# JCLLIB ORDER= extraction
# ---------------------------------------------------------------------------


def _collect_jcllib_order(nodes: List[AstNode]) -> List[str]:
    """Scan the AST for JCLLIB ORDER= statements and return the paths.

    Per JCL rules, JCLLIB must appear before the first EXEC statement.
    We collect all JCLLIB ORDER= entries in declaration order.
    """
    order: List[str] = []
    for node in nodes:
        if isinstance(node, JclJcllib):
            order.extend(node.order)
    return order


# ---------------------------------------------------------------------------
# IncludeResolver
# ---------------------------------------------------------------------------


class IncludeResolver:
    """Resolves INCLUDE MEMBER= directives by expanding them inline.

    Parameters
    ----------
    search_paths:
        Filesystem directories to search for member source files.
        These are searched *after* any JCLLIB ORDER= paths found in
        the AST.
    max_depth:
        Maximum INCLUDE nesting depth (default 15).  Exceeding this
        emits a ``TODO_Marker`` and halts expansion of that branch.
    """

    def __init__(
        self,
        search_paths: Optional[List[Path]] = None,
        max_depth: int = DEFAULT_MAX_INCLUDE_DEPTH,
    ) -> None:
        self._search_paths: List[Path] = list(search_paths or [])
        self._max_depth = max_depth

        # Diagnostics
        self.warnings: List[ParseWarning] = []
        self.todo_markers: List[TodoMarker] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def resolve(self, nodes: List[AstNode]) -> List[AstNode]:
        """Expand all INCLUDE MEMBER= directives in the AST.

        1. Collect JCLLIB ORDER= paths from the AST.
        2. Walk the AST looking for ``JclInclude`` nodes.
        3. For each INCLUDE, locate the member, parse it, and replace
           the INCLUDE node with the parsed statements.
        4. Recurse into expanded content to handle nested INCLUDEs.

        Parameters
        ----------
        nodes:
            The AST node list (output of the transformer / PROC resolver).

        Returns
        -------
        The AST with INCLUDE directives replaced by expanded content.
        """
        jcllib_paths = _collect_jcllib_order(nodes)
        return self._resolve_nodes(
            nodes,
            jcllib_paths=jcllib_paths,
            visited=set(),
            depth=0,
        )

    # ------------------------------------------------------------------
    # Internal resolution
    # ------------------------------------------------------------------

    def _resolve_nodes(
        self,
        nodes: List[AstNode],
        *,
        jcllib_paths: List[str],
        visited: Set[str],
        depth: int,
    ) -> List[AstNode]:
        """Walk nodes and expand INCLUDE directives.

        Parameters
        ----------
        nodes:
            AST nodes to process.
        jcllib_paths:
            JCLLIB ORDER= dataset paths (searched first).
        visited:
            Set of upper-cased member names in the current expansion
            chain, for cycle detection.
        depth:
            Current nesting depth.
        """
        result: List[AstNode] = []

        for node in nodes:
            # Expand INCLUDE directives
            if isinstance(node, JclInclude):
                expanded = self._expand_include(
                    node,
                    jcllib_paths=jcllib_paths,
                    visited=visited,
                    depth=depth,
                )
                result.extend(expanded)
                continue

            # Recurse into IF construct bodies
            if isinstance(node, JclIf):
                resolved_if = JclIf(
                    condition_text=node.condition_text,
                    referenced_steps=list(node.referenced_steps),
                    predicate_kind=node.predicate_kind,
                    then_body=self._resolve_nodes(
                        node.then_body,
                        jcllib_paths=jcllib_paths,
                        visited=visited,
                        depth=depth,
                    ),
                    else_body=self._resolve_nodes(
                        node.else_body,
                        jcllib_paths=jcllib_paths,
                        visited=visited,
                        depth=depth,
                    ),
                    location=node.location,
                    inline_comment=node.inline_comment,
                )
                result.append(resolved_if)
                continue

            # Collect any additional JCLLIB ORDER= paths encountered
            if isinstance(node, JclJcllib):
                jcllib_paths = list(jcllib_paths) + node.order

            result.append(node)

        return result

    # ------------------------------------------------------------------
    # Single INCLUDE expansion
    # ------------------------------------------------------------------

    def _expand_include(
        self,
        include_node: JclInclude,
        *,
        jcllib_paths: List[str],
        visited: Set[str],
        depth: int,
    ) -> List[AstNode]:
        """Expand a single INCLUDE MEMBER= directive.

        Returns the list of AST nodes to insert in place of the INCLUDE.
        """
        member_name = include_node.member_name.upper()
        source_line = (
            include_node.location.line if include_node.location else 0
        )

        # ── Depth limit check ────────────────────────────────────
        if depth >= self._max_depth:
            marker = TodoMarker(
                kind="depth_exceeded",
                reason=(
                    f"INCLUDE nesting depth {depth + 1} exceeds maximum "
                    f"of {self._max_depth} for member {member_name}"
                ),
                original_text=f"INCLUDE MEMBER={member_name}",
                source_line=source_line,
            )
            self.todo_markers.append(marker)
            logger.warning(
                "[INCLUDE Resolver] Depth limit exceeded for member %s "
                "at line %d (depth=%d, max=%d)",
                member_name, source_line, depth + 1, self._max_depth,
            )
            return [include_node]

        # ── Cycle detection ──────────────────────────────────────
        if member_name in visited:
            marker = TodoMarker(
                kind="cycle_detected",
                reason=(
                    f"Circular INCLUDE detected: "
                    f"{' → '.join(sorted(visited))} → {member_name}"
                ),
                original_text=f"INCLUDE MEMBER={member_name}",
                source_line=source_line,
            )
            self.todo_markers.append(marker)
            logger.warning(
                "[INCLUDE Resolver] Cycle detected: %s → %s at line %d",
                " → ".join(sorted(visited)), member_name, source_line,
            )
            return [include_node]

        # ── Locate member source ─────────────────────────────────
        member_source = self._find_member(member_name, jcllib_paths)

        if member_source is None:
            marker = TodoMarker(
                kind="unresolved_include",
                reason=(
                    f"INCLUDE member {member_name} not found in "
                    f"JCLLIB paths or default search paths"
                ),
                original_text=f"INCLUDE MEMBER={member_name}",
                source_line=source_line,
            )
            self.todo_markers.append(marker)
            self.warnings.append(
                ParseWarning(
                    code="W003",
                    message=f"INCLUDE member {member_name} not found",
                    line=source_line,
                )
            )
            logger.warning(
                "[INCLUDE Resolver] Member %s not found at line %d",
                member_name, source_line,
            )
            return [include_node]

        # ── Parse the member source ──────────────────────────────
        try:
            expanded_nodes = _parse_member_source(member_source, member_name)
        except Exception as exc:
            marker = TodoMarker(
                kind="unresolved_include",
                reason=f"Failed to parse INCLUDE member {member_name}: {exc}",
                original_text=f"INCLUDE MEMBER={member_name}",
                source_line=source_line,
            )
            self.todo_markers.append(marker)
            logger.warning(
                "[INCLUDE Resolver] Failed to parse member %s: %s",
                member_name, exc,
            )
            return [include_node]

        # ── Recursively resolve nested INCLUDEs ──────────────────
        new_visited = visited | {member_name}
        expanded_nodes = self._resolve_nodes(
            expanded_nodes,
            jcllib_paths=jcllib_paths,
            visited=new_visited,
            depth=depth + 1,
        )

        logger.debug(
            "[INCLUDE Resolver] Expanded member %s at line %d → %d nodes "
            "(depth=%d)",
            member_name, source_line, len(expanded_nodes), depth + 1,
        )

        return expanded_nodes

    # ------------------------------------------------------------------
    # Member source lookup
    # ------------------------------------------------------------------

    def _find_member(
        self,
        member_name: str,
        jcllib_paths: List[str],
    ) -> Optional[str]:
        """Locate a member's source text by searching paths in order.

        Search order:
        1. JCLLIB ORDER= paths (in declared order)
        2. Default search paths (``self._search_paths``)

        For each directory, we look for a file matching the member name
        (case-insensitive) with no extension, then common JCL extensions.

        Parameters
        ----------
        member_name:
            Upper-cased member name to find.
        jcllib_paths:
            Dataset/directory paths from JCLLIB ORDER= statements.

        Returns
        -------
        The member source text, or ``None`` if not found.
        """
        # Build the combined search order
        all_paths: List[Path] = []
        for p in jcllib_paths:
            all_paths.append(Path(p))
        for p in self._search_paths:
            all_paths.append(p)

        # Common extensions to try (in order)
        extensions = ["", ".jcl", ".JCL", ".proc", ".PROC", ".txt", ".TXT"]

        for search_dir in all_paths:
            if not search_dir.is_dir():
                continue

            for ext in extensions:
                candidate = search_dir / f"{member_name}{ext}"
                if candidate.is_file():
                    try:
                        return candidate.read_text(encoding="utf-8")
                    except Exception as exc:
                        logger.warning(
                            "[INCLUDE Resolver] Error reading %s: %s",
                            candidate, exc,
                        )
                        continue

                # Try lower-case filename on case-sensitive filesystems
                candidate_lower = search_dir / f"{member_name.lower()}{ext}"
                if candidate_lower.is_file():
                    try:
                        return candidate_lower.read_text(encoding="utf-8")
                    except Exception as exc:
                        logger.warning(
                            "[INCLUDE Resolver] Error reading %s: %s",
                            candidate_lower, exc,
                        )
                        continue

        return None
