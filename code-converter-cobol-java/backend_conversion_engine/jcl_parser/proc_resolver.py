"""
PROC resolver — inlines PROC bodies at EXEC points with parameter overrides.

Locates PROC bodies from inline definitions (PROC/PEND pairs in the AST)
or from JCLLIB-specified libraries, pushes a symbol scope with defaults,
applies EXEC overrides, parses the PROC body through the full pipeline,
applies step-override DD references, inserts resolved steps, and pops
the scope.

Includes cycle detection via call-stack tracking and depth-limit
enforcement (default 15 levels).

Requirements: 6.1, 6.2, 6.3, 6.4, 6.5
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from .ast import (
    AstNode,
    JclConcatDD,
    JclDD,
    JclIf,
    JclInclude,
    JclJcllib,
    JclJesControl,
    JclNull,
    JclProc,
    JclSet,
    JclStep,
    ParseWarning,
    TodoMarker,
)
from .symbol_table import SymbolTable

logger = logging.getLogger(__name__)

# Default maximum PROC nesting depth before halting expansion.
DEFAULT_MAX_PROC_DEPTH = 15


# ---------------------------------------------------------------------------
# Inline PROC body collection
# ---------------------------------------------------------------------------


def _collect_inline_procs(nodes: List[AstNode]) -> Dict[str, JclProc]:
    """Scan the AST for inline PROC/PEND definitions and collect their bodies.

    An inline PROC definition is a ``JclProc`` node followed by zero or
    more body statements, terminated by the next ``JclProc`` node (which
    starts a new definition) or by the end of the list.  PEND markers
    have already been consumed by the transformer, so we rely on the
    ``JclProc`` boundary.

    In practice, the transformer emits:
        JclProc(proc_name="MYPROC", defaults={...}, body=[])
        JclStep(...)   ← body statement
        JclDD(...)     ← body statement
        ...
    The body list on the JclProc node is empty at this stage; we
    populate it here by collecting subsequent non-JclProc nodes until
    the next JclProc or a non-body boundary (JclJob, another JclProc).

    Returns a dict mapping upper-cased PROC names to ``JclProc`` nodes
    with their ``body`` lists populated.
    """
    inline_procs: Dict[str, JclProc] = {}
    current_proc: Optional[JclProc] = None
    body_nodes: List[AstNode] = []

    for node in nodes:
        if isinstance(node, JclProc):
            # Flush previous inline PROC if any
            if current_proc is not None:
                current_proc.body = list(body_nodes)
                inline_procs[current_proc.proc_name.upper()] = current_proc
                body_nodes = []
            current_proc = node
            continue

        if current_proc is not None:
            # Nodes that signal the end of an inline PROC body:
            # - A JOB statement (new job)
            # - A JCLLIB statement (must precede PROCs)
            # These are not part of the PROC body.
            from .ast import JclJob

            if isinstance(node, (JclJob, JclJcllib)):
                # Flush the current PROC
                current_proc.body = list(body_nodes)
                inline_procs[current_proc.proc_name.upper()] = current_proc
                current_proc = None
                body_nodes = []
                # Don't collect this node as body
            else:
                body_nodes.append(node)
        # Nodes outside any PROC definition are ignored here

    # Flush last PROC if the stream ended inside one
    if current_proc is not None:
        current_proc.body = list(body_nodes)
        inline_procs[current_proc.proc_name.upper()] = current_proc

    return inline_procs


# ---------------------------------------------------------------------------
# Step-override DD application
# ---------------------------------------------------------------------------


def _apply_step_overrides(
    inlined_steps: List[AstNode],
    overrides: List[JclDD],
) -> List[AstNode]:
    """Apply step-override DD references from the calling EXEC.

    Step overrides have names like ``STEP1.DDNAME`` — the part before
    the dot identifies the step within the PROC, and the part after
    identifies the DD to override (or add).

    Parameters
    ----------
    inlined_steps:
        The resolved PROC body (list of AST nodes).
    overrides:
        DD statements from the calling EXEC that have step-override
        names (``STEP.DDNAME`` format).

    Returns
    -------
    The inlined steps with overrides applied.
    """
    if not overrides:
        return inlined_steps

    # Index overrides by (step_name, dd_name)
    override_map: Dict[tuple, JclDD] = {}
    for dd in overrides:
        if "." in dd.dd_name:
            parts = dd.dd_name.split(".", 1)
            step_key = parts[0].upper()
            dd_key = parts[1].upper()
            override_map[(step_key, dd_key)] = dd

    if not override_map:
        return inlined_steps

    result: List[AstNode] = []
    for node in inlined_steps:
        if isinstance(node, JclStep):
            step_name_upper = node.step_name.upper()
            # Check if any overrides target this step
            new_dds: List[JclDD] = []
            overridden_dd_names: Set[str] = set()

            for dd in node.dd_statements:
                key = (step_name_upper, dd.dd_name.upper())
                if key in override_map:
                    # Replace with override DD
                    override_dd = override_map[key]
                    # Preserve the original dd_name (without step prefix)
                    replaced = JclDD(
                        dd_name=dd.dd_name,
                        dsn=override_dd.dsn if override_dd.dsn is not None else dd.dsn,
                        disp=override_dd.disp if override_dd.disp is not None else dd.disp,
                        sysout=override_dd.sysout if override_dd.sysout is not None else dd.sysout,
                        space=override_dd.space if override_dd.space is not None else dd.space,
                        params={**dd.params, **override_dd.params},
                        instream_data=override_dd.instream_data or dd.instream_data,
                        instream_delimiter=override_dd.instream_delimiter or dd.instream_delimiter,
                        location=override_dd.location or dd.location,
                        inline_comment=override_dd.inline_comment,
                    )
                    new_dds.append(replaced)
                    overridden_dd_names.add(dd.dd_name.upper())
                else:
                    new_dds.append(dd)

            # Add any override DDs that target this step but don't match
            # an existing DD (new DDs added to the step)
            for (s_key, d_key), override_dd in override_map.items():
                if s_key == step_name_upper and d_key not in overridden_dd_names:
                    added = JclDD(
                        dd_name=d_key,
                        dsn=override_dd.dsn,
                        disp=override_dd.disp,
                        sysout=override_dd.sysout,
                        space=override_dd.space,
                        params=dict(override_dd.params),
                        instream_data=override_dd.instream_data,
                        instream_delimiter=override_dd.instream_delimiter,
                        location=override_dd.location,
                        inline_comment=override_dd.inline_comment,
                    )
                    new_dds.append(added)
                    overridden_dd_names.add(d_key)

            # Build a new step with the updated DD list
            node = JclStep(
                step_name=node.step_name,
                pgm=node.pgm,
                proc=node.proc,
                dd_statements=new_dds,
                cond=node.cond,
                parm=node.parm,
                params=dict(node.params),
                overrides=list(node.overrides),
                location=node.location,
                inline_comment=node.inline_comment,
            )
        result.append(node)

    return result



# ---------------------------------------------------------------------------
# Symbol substitution on AST nodes
# ---------------------------------------------------------------------------


def _substitute_node(node: AstNode, symbol_table: SymbolTable) -> AstNode:
    """Apply symbolic variable substitution to an AST node's string fields.

    Returns a new node with substituted values (nodes are dataclasses,
    so we reconstruct rather than mutate).
    """
    source_line = 0
    if node.location is not None:
        source_line = node.location.line

    def _sub(text: Optional[str]) -> Optional[str]:
        if text is None:
            return None
        return symbol_table.substitute(text, source_line=source_line)

    def _sub_dict(d: Dict[str, Any]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for k, v in d.items():
            if isinstance(v, str):
                result[k] = _sub(v)
            elif isinstance(v, list):
                result[k] = [_sub(item) if isinstance(item, str) else item for item in v]
            else:
                result[k] = v
        return result

    if isinstance(node, JclStep):
        return JclStep(
            step_name=node.step_name,
            pgm=_sub(node.pgm),
            proc=_sub(node.proc),
            dd_statements=[_substitute_node(dd, symbol_table) for dd in node.dd_statements],
            cond=_sub(node.cond),
            parm=_sub(node.parm),
            params=_sub_dict(node.params),
            overrides=[_substitute_node(o, symbol_table) for o in node.overrides],
            location=node.location,
            inline_comment=node.inline_comment,
        )

    if isinstance(node, JclDD):
        return JclDD(
            dd_name=node.dd_name,
            dsn=_sub(node.dsn),
            disp=_sub(node.disp),
            sysout=_sub(node.sysout),
            space=_sub(node.space),
            params=_sub_dict(node.params),
            instream_data=node.instream_data,  # instream data is verbatim
            instream_delimiter=node.instream_delimiter,
            location=node.location,
            inline_comment=node.inline_comment,
        )

    if isinstance(node, JclConcatDD):
        return JclConcatDD(
            dd=_substitute_node(node.dd, symbol_table),
            location=node.location,
            inline_comment=node.inline_comment,
        )

    if isinstance(node, JclSet):
        return JclSet(
            assignments={k: _sub(v) or v for k, v in node.assignments.items()},
            location=node.location,
            inline_comment=node.inline_comment,
        )

    if isinstance(node, JclIf):
        return JclIf(
            condition_text=_sub(node.condition_text) or node.condition_text,
            referenced_steps=list(node.referenced_steps),
            predicate_kind=node.predicate_kind,
            then_body=[_substitute_node(n, symbol_table) for n in node.then_body],
            else_body=[_substitute_node(n, symbol_table) for n in node.else_body],
            location=node.location,
            inline_comment=node.inline_comment,
        )

    # For other node types (JclNull, JclJesControl, JclInclude, etc.)
    # no substitution is needed.
    return node


# ---------------------------------------------------------------------------
# Parse PROC body from source text through the full pipeline
# ---------------------------------------------------------------------------


def _parse_proc_source(source: str) -> List[AstNode]:
    """Parse a PROC body source string through preprocess → parse → transform.

    This is used for cataloged PROCs whose source is provided as a string
    from the proc_library.

    Returns the list of AST nodes from the parsed source.
    """
    from .preprocessor import preprocess
    from .parser import parse_statements
    from .transformer import transform

    preprocess_result = preprocess(source)
    raw_parse_result = parse_statements(preprocess_result)
    nodes, _ = transform(raw_parse_result)
    return nodes


# ---------------------------------------------------------------------------
# ProcResolver
# ---------------------------------------------------------------------------


class ProcResolver:
    """Resolves PROC references by inlining PROC bodies at EXEC points.

    Parameters
    ----------
    proc_library:
        Mapping of upper-cased PROC names to their JCL source text.
        Used for cataloged PROCs that are not defined inline.
    symbol_table:
        The symbol table for scoped variable resolution.
    max_depth:
        Maximum PROC nesting depth (default 15).  Exceeding this emits
        a ``TODO_Marker`` and halts expansion of that branch.
    """

    def __init__(
        self,
        proc_library: Optional[Dict[str, str]] = None,
        symbol_table: Optional[SymbolTable] = None,
        max_depth: int = DEFAULT_MAX_PROC_DEPTH,
    ) -> None:
        self._proc_library: Dict[str, str] = {}
        if proc_library:
            # Normalise keys to upper-case
            self._proc_library = {k.upper(): v for k, v in proc_library.items()}

        self._symbol_table = symbol_table or SymbolTable()
        self._max_depth = max_depth

        # Diagnostics
        self.warnings: List[ParseWarning] = []
        self.todo_markers: List[TodoMarker] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def resolve(self, nodes: List[AstNode]) -> List[AstNode]:
        """Resolve all PROC references in the AST.

        1. Collect inline PROC definitions (PROC/PEND pairs).
        2. Walk the AST looking for EXEC steps that reference a PROC.
        3. For each PROC reference, inline the body with overrides.

        Parameters
        ----------
        nodes:
            The AST node list (output of the transformer).

        Returns
        -------
        The AST with PROC references replaced by inlined bodies.
        """
        # Collect inline PROC definitions
        inline_procs = _collect_inline_procs(nodes)

        # Process SET statements at the top level into the symbol table
        for node in nodes:
            if isinstance(node, JclSet):
                for name, value in node.assignments.items():
                    self._symbol_table.define(name, value)

        # Resolve PROC references with an empty call stack
        resolved = self._resolve_nodes(nodes, inline_procs, call_stack=[], depth=0)
        return resolved

    # ------------------------------------------------------------------
    # Internal resolution
    # ------------------------------------------------------------------

    def _resolve_nodes(
        self,
        nodes: List[AstNode],
        inline_procs: Dict[str, JclProc],
        call_stack: List[str],
        depth: int,
    ) -> List[AstNode]:
        """Walk nodes and inline PROC references.

        Parameters
        ----------
        nodes:
            AST nodes to process.
        inline_procs:
            Known inline PROC definitions.
        call_stack:
            Current PROC call stack for cycle detection.
        depth:
            Current nesting depth.
        """
        result: List[AstNode] = []

        for node in nodes:
            # Skip inline PROC definitions — they've been collected
            if isinstance(node, JclProc):
                continue

            # Process SET statements into the current scope
            if isinstance(node, JclSet):
                for name, value in node.assignments.items():
                    self._symbol_table.define(name, value)
                result.append(node)
                continue

            # Check EXEC steps for PROC references
            if isinstance(node, JclStep) and self._is_proc_reference(node):
                inlined = self._inline_proc(
                    node, inline_procs, call_stack, depth,
                )
                result.extend(inlined)
                continue

            # Recurse into IF construct bodies
            if isinstance(node, JclIf):
                resolved_if = JclIf(
                    condition_text=node.condition_text,
                    referenced_steps=list(node.referenced_steps),
                    predicate_kind=node.predicate_kind,
                    then_body=self._resolve_nodes(
                        node.then_body, inline_procs, call_stack, depth,
                    ),
                    else_body=self._resolve_nodes(
                        node.else_body, inline_procs, call_stack, depth,
                    ),
                    location=node.location,
                    inline_comment=node.inline_comment,
                )
                result.append(resolved_if)
                continue

            result.append(node)

        return result

    # ------------------------------------------------------------------
    # PROC reference detection
    # ------------------------------------------------------------------

    @staticmethod
    def _is_proc_reference(step: JclStep) -> bool:
        """Return True if the EXEC step references a PROC (not PGM=)."""
        # If PGM= is set, it's a program execution, not a PROC call
        if step.pgm:
            return False
        # If proc= is set explicitly, or there's a positional proc name
        if step.proc:
            return True
        return False

    # ------------------------------------------------------------------
    # PROC inlining
    # ------------------------------------------------------------------

    def _inline_proc(
        self,
        exec_node: JclStep,
        inline_procs: Dict[str, JclProc],
        call_stack: List[str],
        depth: int,
    ) -> List[AstNode]:
        """Inline a single PROC at the EXEC point.

        Returns the list of AST nodes to insert in place of the EXEC.
        """
        proc_name = (exec_node.proc or "").upper()
        source_line = exec_node.location.line if exec_node.location else 0

        # ── Depth limit check ────────────────────────────────────
        if depth >= self._max_depth:
            marker = TodoMarker(
                kind="depth_exceeded",
                reason=(
                    f"PROC nesting depth {depth + 1} exceeds maximum "
                    f"of {self._max_depth} for PROC {proc_name}"
                ),
                original_text=f"EXEC {proc_name}",
                source_line=source_line,
            )
            self.todo_markers.append(marker)
            logger.warning(
                "[PROC Resolver] Depth limit exceeded for PROC %s at line %d "
                "(depth=%d, max=%d)",
                proc_name, source_line, depth + 1, self._max_depth,
            )
            return [exec_node]

        # ── Cycle detection ──────────────────────────────────────
        if proc_name in call_stack:
            marker = TodoMarker(
                kind="cycle_detected",
                reason=(
                    f"Recursive PROC invocation detected: "
                    f"{' → '.join(call_stack)} → {proc_name}"
                ),
                original_text=f"EXEC {proc_name}",
                source_line=source_line,
            )
            self.todo_markers.append(marker)
            logger.warning(
                "[PROC Resolver] Cycle detected: %s → %s at line %d",
                " → ".join(call_stack), proc_name, source_line,
            )
            return [exec_node]

        # ── Locate PROC body ────────────────────────────────────
        proc_body_nodes: Optional[List[AstNode]] = None
        proc_defaults: Dict[str, str] = {}

        # 1. Check inline definitions first
        if proc_name in inline_procs:
            inline_proc = inline_procs[proc_name]
            proc_defaults = dict(inline_proc.defaults)
            # Deep-copy the body so each invocation is independent (Req 6.5)
            proc_body_nodes = _deep_copy_nodes(inline_proc.body)

        # 2. Check cataloged PROC library
        elif proc_name in self._proc_library:
            proc_source = self._proc_library[proc_name]
            try:
                parsed_nodes = _parse_proc_source(proc_source)
                # The parsed source may contain a JclProc node with defaults
                # followed by body statements
                proc_defaults, proc_body_nodes = _extract_proc_from_parsed(
                    parsed_nodes,
                )
            except Exception as exc:
                marker = TodoMarker(
                    kind="unresolved_proc",
                    reason=f"Failed to parse PROC {proc_name}: {exc}",
                    original_text=f"EXEC {proc_name}",
                    source_line=source_line,
                )
                self.todo_markers.append(marker)
                logger.warning(
                    "[PROC Resolver] Failed to parse PROC %s: %s",
                    proc_name, exc,
                )
                return [exec_node]

        # 3. PROC not found
        if proc_body_nodes is None:
            marker = TodoMarker(
                kind="unresolved_proc",
                reason=f"PROC {proc_name} not found in inline definitions or library",
                original_text=f"EXEC {proc_name}",
                source_line=source_line,
            )
            self.todo_markers.append(marker)
            self.warnings.append(
                ParseWarning(
                    code="W002",
                    message=f"PROC {proc_name} not found in library",
                    line=source_line,
                )
            )
            logger.warning(
                "[PROC Resolver] PROC %s not found at line %d",
                proc_name, source_line,
            )
            return [exec_node]

        # ── Push symbol scope with PROC defaults ─────────────────
        self._symbol_table.push_scope(defaults=proc_defaults)

        # ── Apply EXEC parameter overrides ───────────────────────
        exec_overrides = self._extract_exec_overrides(exec_node)
        for name, value in exec_overrides.items():
            self._symbol_table.define(name, value)

        # ── Substitute symbols in the PROC body ─────────────────
        resolved_body = [
            _substitute_node(node, self._symbol_table)
            for node in proc_body_nodes
        ]

        # ── Apply step-override DD references ────────────────────
        step_override_dds = [
            dd for dd in exec_node.overrides
            if "." in dd.dd_name
        ]
        resolved_body = _apply_step_overrides(resolved_body, step_override_dds)

        # ── Recursively resolve nested PROC references ───────────
        new_call_stack = call_stack + [proc_name]
        resolved_body = self._resolve_nodes(
            resolved_body, inline_procs, new_call_stack, depth + 1,
        )

        # ── Pop symbol scope ─────────────────────────────────────
        self._symbol_table.pop_scope()

        logger.debug(
            "[PROC Resolver] Inlined PROC %s at line %d → %d nodes (depth=%d)",
            proc_name, source_line, len(resolved_body), depth + 1,
        )

        return resolved_body

    # ------------------------------------------------------------------
    # Extract EXEC parameter overrides
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_exec_overrides(exec_node: JclStep) -> Dict[str, str]:
        """Extract symbolic parameter overrides from an EXEC statement.

        EXEC overrides are keyword parameters on the EXEC statement that
        are not standard EXEC keywords (PGM, PROC, COND, PARM, etc.).
        These are passed as symbolic variable overrides to the PROC.
        """
        # Standard EXEC keywords that are NOT symbolic overrides
        _EXEC_KEYWORDS = {
            "PGM", "PROC", "COND", "PARM", "ACCT", "ADDRSPC",
            "DYNAMNBR", "PERFORM", "RD", "REGION", "TIME",
            "DPRTY", "PARMDD",
        }

        overrides: Dict[str, str] = {}
        for key, value in exec_node.params.items():
            if key.startswith("__"):
                continue  # skip internal keys like __positional__
            if key.upper() in _EXEC_KEYWORDS:
                continue
            # This is a symbolic override for the PROC
            if isinstance(value, str):
                overrides[key.upper()] = value
            else:
                overrides[key.upper()] = str(value)

        return overrides


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_proc_from_parsed(
    nodes: List[AstNode],
) -> tuple:
    """Extract PROC defaults and body from a parsed PROC source.

    A cataloged PROC source typically starts with a PROC statement
    (with defaults) followed by body statements.  If no PROC statement
    is found, all nodes are treated as the body with empty defaults.

    Returns (defaults_dict, body_nodes).
    """
    defaults: Dict[str, str] = {}
    body: List[AstNode] = []
    found_proc = False

    for node in nodes:
        if isinstance(node, JclProc) and not found_proc:
            defaults = dict(node.defaults)
            found_proc = True
            continue
        body.append(node)

    return defaults, body


def _deep_copy_nodes(nodes: List[AstNode]) -> List[AstNode]:
    """Create independent copies of AST nodes for PROC invocation isolation.

    Each PROC invocation must have its own copy of the body so that
    symbol substitution in one invocation doesn't affect another (Req 6.5).
    """
    import copy
    return [copy.deepcopy(node) for node in nodes]
