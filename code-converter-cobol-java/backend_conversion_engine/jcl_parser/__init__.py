"""
jcl_parser — Lark grammar-based JCL parser package.

Replaces the handwritten regex parser in jcl_plugin.py with a formal
grammar-based parser derived from the Zowe BNF reference.  Produces the
same typed AST nodes (JclJob, JclStep, JclDD) consumed by the Spring
Batch code generation pipeline.

Public API
----------
    parse_jcl(source, **opts) -> ParseResult

The ``lark`` package is an optional dependency — it is imported lazily
so that environments without it still function (the caller falls back
to the regex parser).

Requirements: 10.1, 10.2, 12.4
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from .ast import (
    AstNode,
    JclJob,
    JclProc,
    JclSet,
    ParseWarning,
    TodoMarker,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ParseResult — top-level return type
# ---------------------------------------------------------------------------


@dataclass
class ParseResult:
    """Output of the full JCL parsing pipeline.

    Attributes
    ----------
    jobs : list of JclJob
        Top-level JOB nodes extracted from the AST.
    procs : list of JclProc
        Inline PROC definitions found in the source.
    warnings : list of ParseWarning
        Non-fatal diagnostics emitted during parsing.
    todo_markers : list of TodoMarker
        Sentinels for constructs the parser could not resolve.
    line_map : dict
        Mapping from logical statement index to original source line
        numbers (one-to-many).
    """

    jobs: List[JclJob] = field(default_factory=list)
    procs: List[JclProc] = field(default_factory=list)
    warnings: List[ParseWarning] = field(default_factory=list)
    todo_markers: List[TodoMarker] = field(default_factory=list)
    line_map: Dict[int, List[int]] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Pipeline helpers
# ---------------------------------------------------------------------------


def _collect_jobs_and_procs(
    nodes: List[AstNode],
) -> tuple:
    """Partition the flat AST into jobs and standalone procs.

    Jobs are identified by :class:`JclJob` nodes.  Steps and DDs that
    follow a JOB are attached to that job.  Inline PROC definitions
    (already collected by the PROC resolver) are returned separately.

    Returns ``(jobs, procs)``.
    """
    from .ast import JclDD, JclStep, JclConcatDD, JclIf

    jobs: List[JclJob] = []
    procs: List[JclProc] = []
    current_job: Optional[JclJob] = None
    current_step: Optional[JclStep] = None

    for node in nodes:
        if isinstance(node, JclJob):
            current_job = node
            current_step = None
            jobs.append(node)
            continue

        if isinstance(node, JclProc):
            procs.append(node)
            continue

        if isinstance(node, JclStep):
            current_step = node
            if current_job is not None:
                current_job.steps.append(node)
            else:
                # Step without a preceding JOB — create an implicit job
                current_job = JclJob(job_name="IMPLICIT", steps=[node])
                jobs.append(current_job)
            continue

        if isinstance(node, (JclDD, JclConcatDD)):
            dd_node = node.dd if isinstance(node, JclConcatDD) else node
            if current_step is not None:
                current_step.dd_statements.append(dd_node)
            continue

        if isinstance(node, JclSet):
            # Attach symbolic vars to the current job
            if current_job is not None:
                current_job.symbolic_vars.update(node.assignments)
            continue

        # Other node types (JclIf, JclInclude, JclJesControl, etc.)
        # are kept in the flat AST but not attached to jobs for now.

    return jobs, procs


def _apply_symbol_substitution(
    nodes: List[AstNode],
    *,
    unresolved_symbol_policy: str,
    system_symbols: Optional[Set[str]],
) -> tuple:
    """Run symbol-table substitution over the AST.

    Processes SET statements to populate the symbol table, then
    substitutes ``&NAME`` references in all node string fields.

    Returns ``(substituted_nodes, warnings, todo_markers)``.
    """
    from .symbol_table import SymbolTable

    sym = SymbolTable(
        system_symbols=system_symbols,
        unresolved_symbol_policy=unresolved_symbol_policy,
    )

    # First pass: collect SET definitions at the top level
    for node in nodes:
        if isinstance(node, JclSet):
            for name, value in node.assignments.items():
                sym.define(name, value)

    # Second pass: substitute in all nodes
    from .proc_resolver import _substitute_node

    substituted = [_substitute_node(n, sym) for n in nodes]

    return substituted, list(sym.warnings), list(sym.todo_markers)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def parse_jcl(
    source: str,
    *,
    proc_library: Optional[Dict[str, str]] = None,
    include_search_paths: Optional[List[Path]] = None,
    unresolved_symbol_policy: str = "warn_preserve",
    system_symbols: Optional[Set[str]] = None,
    max_proc_depth: int = 15,
    max_include_depth: int = 15,
    max_instream_bytes: int = 10 * 1024 * 1024,
) -> ParseResult:
    """Parse JCL source through the full Lark grammar pipeline.

    Pipeline stages::

        preprocess → parse → transform → symbol table
                   → PROC resolver → INCLUDE resolver

    Parameters
    ----------
    source : str
        Raw JCL source text (UTF-8).
    proc_library : dict, optional
        Mapping of PROC names to their JCL source text for cataloged
        PROCs not defined inline.
    include_search_paths : list of Path, optional
        Filesystem directories to search for INCLUDE members.
    unresolved_symbol_policy : str
        Policy for unresolved symbolic variables:
        ``'error'``, ``'warn_preserve'``, or ``'warn_todo'``.
    system_symbols : set of str, optional
        JES system symbol names (without ``&``) to pass through
        unchanged.  Defaults to a standard set.
    max_proc_depth : int
        Maximum PROC nesting depth (default 15).
    max_include_depth : int
        Maximum INCLUDE nesting depth (default 15).
    max_instream_bytes : int
        Maximum bytes for an instream block before spooling to a temp
        file (default 10 MB).

    Returns
    -------
    ParseResult
        Jobs, procs, warnings, TODO markers, and line map.

    Raises
    ------
    ImportError
        If the ``lark`` package is not installed.  The caller
        (``JclDialectPlugin``) catches this and falls back to the
        regex parser.
    """
    # Lazy imports — lark is optional (Req 10.1, 10.2)
    from .preprocessor import preprocess
    from .parser import parse_statements
    from .transformer import transform
    from .symbol_table import SymbolTable
    from .proc_resolver import ProcResolver
    from .include_resolver import IncludeResolver

    all_warnings: List[ParseWarning] = []
    all_todo_markers: List[TodoMarker] = []

    # ── Stage 1: Preprocess ──────────────────────────────────────
    preprocess_result = preprocess(
        source,
        max_instream_bytes=max_instream_bytes,
    )
    line_map = dict(preprocess_result.line_map)

    # ── Stage 2: Parse (Lark grammar) ────────────────────────────
    raw_parse_result = parse_statements(preprocess_result)

    # ── Stage 3: Transform (Lark tree → typed AST) ───────────────
    nodes, transform_markers = transform(raw_parse_result)
    all_todo_markers.extend(transform_markers)

    # Release the raw parse trees — they are no longer needed (Req 12.4)
    raw_parse_result.trees.clear()
    del raw_parse_result

    # ── Stage 4: Symbol table substitution ───────────────────────
    sym_table = SymbolTable(
        system_symbols=system_symbols,
        unresolved_symbol_policy=unresolved_symbol_policy,
    )

    # Collect top-level SET definitions
    for node in nodes:
        if isinstance(node, JclSet):
            for name, value in node.assignments.items():
                sym_table.define(name, value)

    # ── Stage 5: PROC resolution ────────────────────────────────
    proc_resolver = ProcResolver(
        proc_library=proc_library,
        symbol_table=sym_table,
        max_depth=max_proc_depth,
    )
    nodes = proc_resolver.resolve(nodes)
    all_warnings.extend(proc_resolver.warnings)
    all_todo_markers.extend(proc_resolver.todo_markers)

    # ── Stage 6: INCLUDE resolution ─────────────────────────────
    include_resolver = IncludeResolver(
        search_paths=include_search_paths,
        max_depth=max_include_depth,
    )
    nodes = include_resolver.resolve(nodes)
    all_warnings.extend(include_resolver.warnings)
    all_todo_markers.extend(include_resolver.todo_markers)

    # Collect symbol-table diagnostics
    all_warnings.extend(sym_table.warnings)
    all_todo_markers.extend(sym_table.todo_markers)

    # ── Partition into jobs and procs ────────────────────────────
    jobs, procs = _collect_jobs_and_procs(nodes)

    return ParseResult(
        jobs=jobs,
        procs=procs,
        warnings=all_warnings,
        todo_markers=all_todo_markers,
        line_map=line_map,
    )
