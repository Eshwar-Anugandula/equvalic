"""
Rule-Based COBOL Program Summarizer

Generates program summaries deterministically from IR data and dependency graphs
without any LLM calls. Produces output conforming to ProgramSummarySchema.

This replaces the LLM-based OrchestratorAgent + SummarizerAgent workflow for
the batch analysis pipeline, reducing per-program summarization from 10-30s
(LLM) to <100ms (deterministic).
"""

import json
import re
import time
from typing import Dict, Any, List, Optional
from pathlib import Path
from datetime import datetime

from jinja2 import Environment, FileSystemLoader, select_autoescape
from core.ir_schemas import validate_program_summary

# Jinja2 environment for markdown template rendering
_TEMPLATE_DIR = Path(__file__).parent / "templates"
_jinja_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape([]),  # no HTML escaping for markdown
    trim_blocks=True,
    lstrip_blocks=True,
)


# ---------------------------------------------------------------------------
# IR Data Extraction Helpers
# ---------------------------------------------------------------------------

def _count_cics_vs_sql(metadata: Dict[str, Any]) -> tuple:
    """Split sql_statements into CICS count vs DB2 SQL count. Returns (cics_count, sql_count)."""
    sql_meta = metadata.get("sql_statements", {})
    total = sql_meta.get("count", 0)
    if total == 0:
        return (0, 0)
    types = sql_meta.get("types", [])
    if isinstance(types, dict):
        types = list(types.keys()) if types else []
    types = [t for t in types if t]
    all_cics = types and all((t or "").upper().startswith("CICS_") for t in types)
    if all_cics:
        return (total, 0)
    cics_commands = metadata.get("dialects", {}).get("cics", {}).get("commands", [])
    cics_count = len(cics_commands) if cics_commands else 0
    sql_count = max(0, total - cics_count)
    return (cics_count, sql_count)


def _count_if_branches(statements: List[Dict]) -> int:
    """
    RCA Gap 4: Count logical branches in IF/ELSE IF/ELSE structure.
    Each IF adds 1 (then); each ELSE IF adds 1; final ELSE adds 1.
    """
    total = 0
    for stmt in statements or []:
        if stmt.get("stype") == "IF":
            total += 1  # then branch
            data = stmt.get("data") or {}
            else_stmts = data.get("else_statements") or []
            if else_stmts:
                first = else_stmts[0]
                if first.get("stype") == "IF":
                    total += _count_if_branches(else_stmts)  # ELSE IF chain
                else:
                    total += 1  # ELSE block (non-IF statements)
    return total


def _count_statement_types(ir_data: Dict[str, Any]) -> Dict[str, int]:
    """
    Count all statement types across all paragraphs.
    Issue 8: For EVALUATE, also count when_clauses as EVALUATE_BRANCHES for accurate branch reporting.
    RCA Gap 4: For IF, count logical branches (IF_BRANCHES) including ELSE IF and ELSE.
    """
    counts: Dict[str, int] = {}
    evaluate_branches = 0
    if_branches_total = 0

    def _walk_statements(statements: List[Dict], at_top_level: bool = True) -> None:
        nonlocal evaluate_branches, if_branches_total
        for stmt in statements or []:
            stype = stmt.get("stype", "UNKNOWN")
            counts[stype] = counts.get(stype, 0) + 1
            if stype == "EVALUATE":
                when_clauses = (stmt.get("data") or {}).get("when_clauses", [])
                evaluate_branches += max(1, len(when_clauses))
            if stype == "IF" and at_top_level:
                if_branches_total += _count_if_branches([stmt])
            # Recurse into nested statements (IF, PERFORM, etc.)
            for key in ("then_statements", "else_statements", "inline_statements"):
                nested = (stmt.get("data") or {}).get(key, [])
                if nested:
                    _walk_statements(nested, at_top_level=False)

    for para in ir_data.get("control_flow", {}).get("paragraphs", []):
        _walk_statements(para.get("statements", []))

    if evaluate_branches > 0:
        counts["EVALUATE_BRANCHES"] = evaluate_branches
    if if_branches_total > 0:
        counts["IF_BRANCHES"] = if_branches_total
    return counts


def _is_subprogram(program_name: str, dep_graph: Dict[str, Any], project_dep_graph: Optional[Dict[str, Any]] = None) -> bool:
    """
    Issue 2 fix: Detect if program is called by others (subprogram) but does not call others.
    Uses project_dep_graph edges or dep_graph calls structure.
    """
    if project_dep_graph:
        edges = project_dep_graph.get("edges", [])
        callers = set(e["from"] for e in edges if e.get("type") == "CALL")
        callees = set(e["to"] for e in edges if e.get("type") == "CALL")
        # Subprogram: is a callee (called by someone) and not a caller
        return program_name.upper() in {c.upper() for c in callees} and program_name.upper() not in {c.upper() for c in callers}
    calls = dep_graph.get("calls", {})
    all_callees = set()
    for callee_list in calls.values():
        if isinstance(callee_list, list):
            all_callees.update(c.upper() for c in callee_list if c)
    callers = set(c.upper() for c in calls.keys() if c)
    prog_upper = program_name.upper()
    return prog_upper in all_callees and prog_upper not in callers


def _detect_program_type(
    ir_data: Dict[str, Any],
    stmt_counts: Dict[str, int],
    dep_graph: Optional[Dict[str, Any]] = None,
    project_dep_graph: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Detect whether program is BATCH, CICS_ONLINE, CLI, SUBPROGRAM, etc.
    Issue 2-3 fix: Subprogram detection, tighter CLI, improved batch.
    """
    metadata = ir_data.get("metadata", {})
    program_name = ir_data.get("program_name", "UNKNOWN")
    io_files = ir_data.get("io", {}).get("files", [])
    # RCA: IR.io.files may be empty; fallback to dep_graph.files for program
    if not io_files and dep_graph:
        dep_files = dep_graph.get("files", {})
        prog_files = dep_files.get(program_name, []) if isinstance(dep_files, dict) else []
        if isinstance(prog_files, list) and prog_files:
            patterns = dep_graph.get("file_access_patterns", {}).get(program_name, {}) or {}
            io_files = []
            for f in prog_files:
                pats = patterns.get(f, []) if isinstance(patterns, dict) else []
                role = "OUTPUT" if any("WRITE" in str(p) for p in pats) else "INPUT"
                io_files.append({"name": f, "role": role})
        elif isinstance(prog_files, list) and prog_files:
            io_files = [{"name": f, "role": "UNKNOWN"} for f in prog_files]

    # CICS detection
    if ir_data.get("uses_cics") or ir_data.get("program_type") == "CICS_ONLINE":
        return "CICS_ONLINE"
    dialects = metadata.get("dialects", {})
    if dialects.get("cics"):
        return "CICS_ONLINE"

    # SQL / DB2 detection
    has_sql = bool(metadata.get("sql_statements", {}).get("count", 0))
    if dialects.get("db2"):
        has_sql = True

    has_input = any(f.get("role") == "INPUT" for f in io_files)
    has_output = any(f.get("role") == "OUTPUT" for f in io_files)

    has_display = stmt_counts.get("DISPLAY", 0) > 0
    has_accept = stmt_counts.get("ACCEPT", 0) > 0

    # Issue 2: Subprogram detection - program called by others, no interactive I/O
    if dep_graph or project_dep_graph:
        if _is_subprogram(program_name, dep_graph or {}, project_dep_graph):
            return "SUBPROGRAM"

    # Batch: file I/O (input and/or output)
    if len(io_files) > 0 and (has_input or has_output):
        return "BATCH"
    if has_input and has_output:
        return "BATCH"

    # Issue 3: CLI only when explicit user I/O (DISPLAY or ACCEPT)
    if (has_display or has_accept) and len(io_files) <= 1:
        return "CLI"

    # DB2 batch: SQL without file I/O
    if has_sql and not io_files:
        return "DB2_BATCH"

    # File-only batch (files present but role may not be set)
    if len(io_files) > 0:
        return "BATCH"

    # Default: CLI only if has user I/O, else generic
    if has_display or has_accept:
        return "CLI"
    return "CLI"


# ---------------------------------------------------------------------------
# Summary Field Generators
# ---------------------------------------------------------------------------

def _extract_purpose(
    ir_data: Dict[str, Any],
    dep_graph: Dict[str, Any],
    program_type: str,
    stmt_counts: Dict[str, int],
    classification_override: Optional[Dict[str, Any]] = None,
) -> str:
    """Infer a short purpose string from IR patterns."""
    program_name = ir_data.get("program_name", "UNKNOWN")
    metadata = ir_data.get("metadata", {})
    io_files = ir_data.get("io", {}).get("files", [])
    records = ir_data.get("data_model", {}).get("records", [])
    paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])

    parts: List[str] = []

    # Type-based prefix (Issue 2: add SUBPROGRAM; RCA Gap 3: classification fallback)
    type_labels = {
        "CICS_ONLINE": "Online transaction processing",
        "BATCH": "Batch processing",
        "DB2_BATCH": "Database batch processing",
        "CLI": "Interactive/utility",
        "SUBPROGRAM": "Subprogram",
    }
    # RCA 1.2: Unconditional classification override - check Subprograms first
    effective_type = program_type
    if classification_override:
        prog_upper = program_name.upper()
        subprograms = classification_override.get("programs_by_role", {}).get("Subprograms", [])
        if prog_upper in {p.upper() for p in subprograms if p}:
            effective_type = "SUBPROGRAM"
        elif program_type == "CLI":
            # Fallback: upgrade CLI to BATCH/DB2_BATCH when classification says so
            batch_list = classification_override.get("programs_by_environment", {}).get("Batch", [])
            db2_list = classification_override.get("programs_by_data_access", {}).get("DB2", [])
            batch_db2_list = classification_override.get("programs_by_type", {}).get("Batch-DB2", [])
            if prog_upper in {p.upper() for p in (batch_db2_list or [])} or prog_upper in {p.upper() for p in (db2_list or [])}:
                effective_type = "DB2_BATCH"
            elif prog_upper in {p.upper() for p in (batch_list or [])}:
                effective_type = "BATCH"
    parts.append(type_labels.get(effective_type, "COBOL"))

    # Feature hints (separate CICS from SQL terminology)
    cics_count, sql_count = _count_cics_vs_sql(metadata)
    if cics_count > 0 and sql_count > 0:
        parts.append(f"with {cics_count} CICS command(s) and {sql_count} SQL statement(s)")
    elif cics_count > 0:
        parts.append(f"with {cics_count} CICS command(s)")
    elif sql_count > 0:
        parts.append(f"with {sql_count} SQL statement(s)")

    arithmetic = sum(stmt_counts.get(s, 0) for s in ["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE"])
    if arithmetic > 5:
        parts.append("involving significant arithmetic/calculations")

    call_count = stmt_counts.get("CALL", 0)
    if call_count:
        parts.append(f"calling {call_count} external program(s)")

    if io_files:
        file_names = [f.get("name", "UNNAMED") for f in io_files[:3]]
        parts.append(f"operating on files: {', '.join(file_names)}")

    return f"{program_name}: {' '.join(parts)}" if parts else f"{program_name}: COBOL program"


def _extract_overview(
    ir_data: Dict[str, Any],
    dep_graph: Dict[str, Any],
    program_type: str,
    stmt_counts: Dict[str, int],
) -> str:
    """Build a detailed overview paragraph from IR data."""
    program_name = ir_data.get("program_name", "UNKNOWN")
    metadata = ir_data.get("metadata", {})
    records = ir_data.get("data_model", {}).get("records", [])
    paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
    io_files = ir_data.get("io", {}).get("files", [])
    entry_point = ir_data.get("control_flow", {}).get("entry_point", "N/A")

    total_stmts = sum(stmt_counts.values())
    total_fields = sum(len(r.get("fields", [])) for r in records)

    lines: List[str] = []
    lines.append(
        f"{program_name} is a {program_type.replace('_', ' ').lower()} COBOL program "
        f"with {len(paragraphs)} paragraph(s), {len(records)} data record(s) "
        f"({total_fields} field(s)), and {total_stmts} statement(s)."
    )

    if entry_point and entry_point != "N/A":
        lines.append(f"Execution begins at paragraph {entry_point}.")

    if io_files:
        file_descs = []
        for f in io_files:
            role = f.get("role", "UNKNOWN")
            name = f.get("name", "UNNAMED")
            org = f.get("organization", "")
            file_descs.append(f"{name} ({role}{', ' + org if org else ''})")
        lines.append(f"File operations: {'; '.join(file_descs)}.")

    cics_count, sql_count = _count_cics_vs_sql(metadata)
    if cics_count > 0:
        lines.append(f"Uses {cics_count} CICS command(s).")
    if sql_count > 0:
        sql_types = metadata.get("sql_statements", {}).get("types", [])
        sql_only = [t for t in (sql_types if isinstance(sql_types, list) else list(sql_types or []))
                     if not (t or "").upper().startswith("CICS_")]
        if sql_only:
            lines.append(f"Embedded SQL: {', '.join(sql_only)}.")
        else:
            lines.append(f"Contains {sql_count} embedded SQL statement(s).")

    # Call dependencies
    calls = dep_graph.get("calls", {})
    prog_calls = calls.get(program_name, [])
    if prog_calls:
        lines.append(f"Calls external programs: {', '.join(prog_calls)}.")

    return " ".join(lines)


def _extract_data_structures(ir_data: Dict[str, Any]) -> Dict[str, Any]:
    """Map IR data_model to summary data_structures schema."""
    records_out: List[Dict[str, Any]] = []
    variables_out: List[Dict[str, Any]] = []

    for record in ir_data.get("data_model", {}).get("records", []):
        rec_name = record.get("name", "UNNAMED")
        fields_raw = record.get("fields", [])

        fields_out = []
        for f in fields_raw:
            field_entry: Dict[str, Any] = {
                "name": f.get("name", "UNNAMED"),
                "type": f.get("type", "UNKNOWN"),
            }
            pic = f.get("pic")
            if pic:
                field_entry["description"] = f"PIC {pic}"
            else:
                field_entry["description"] = f.get("type", "GROUP")
            fields_out.append(field_entry)

        rec_entry: Dict[str, Any] = {
            "name": rec_name,
            "description": f"Level {record.get('level', 1)} data record with {len(fields_raw)} field(s)",
            "fields": fields_out,
        }
        records_out.append(rec_entry)

        # Top-level records also become variables
        if record.get("level") in (1, 77):
            variables_out.append({
                "name": rec_name,
                "type": "GROUP" if fields_raw else "ELEMENTARY",
                "description": f"Level {record.get('level', 1)} record",
            })

    return {"records": records_out, "variables": variables_out}


def _extract_control_flow(ir_data: Dict[str, Any]) -> Dict[str, Any]:
    """Map IR control_flow to summary control_flow schema."""
    cf = ir_data.get("control_flow", {})
    entry_point = cf.get("entry_point", "")
    paragraphs_raw = cf.get("paragraphs", [])

    paragraphs_out: List[Dict[str, Any]] = []
    perform_targets: List[str] = []

    for para in paragraphs_raw:
        para_name = para.get("name", "UNNAMED")
        stmts = para.get("statements", [])

        # Summarize statement types in this paragraph
        stmt_type_counts: Dict[str, int] = {}
        for s in stmts:
            stype = s.get("stype", "UNKNOWN")
            stmt_type_counts[stype] = stmt_type_counts.get(stype, 0) + 1
            if stype == "PERFORM":
                target = s.get("data", {}).get("paragraph")
                if target:
                    perform_targets.append(target)

        # RCA Gap 4: Add IF branch count when IF/ELSE IF/ELSE structure present
        desc_parts = [f"{count} {stype}" for stype, count in sorted(stmt_type_counts.items())]
        if stmt_type_counts.get("IF", 0) > 0:
            if_branches = _count_if_branches(stmts)
            if if_branches > stmt_type_counts.get("IF", 0):
                desc_parts.append(f"({if_branches} branches)")
        description = f"Contains {len(stmts)} statement(s): {', '.join(desc_parts)}" if desc_parts else "Empty paragraph"

        # Keep statement type names for the statements array
        stmt_names = [s.get("stype", "UNKNOWN") for s in stmts]

        paragraphs_out.append({
            "name": para_name,
            "description": description,
            "statements": stmt_names,
        })

    # Build flow description
    if entry_point and paragraphs_out:
        flow_parts = [f"Program execution starts at {entry_point}."]
        if perform_targets:
            unique_targets = list(dict.fromkeys(perform_targets))  # preserve order, remove dupes
            flow_parts.append(f"PERFORM call chain: {' → '.join(unique_targets[:10])}.")
        flow_description = " ".join(flow_parts)
    else:
        flow_description = "No explicit control flow detected."

    return {
        "entry_point": entry_point or "",
        "paragraphs": paragraphs_out,
        "flow_description": flow_description,
    }


def _extract_io_operations(ir_data: Dict[str, Any], stmt_counts: Dict[str, int]) -> Dict[str, Any]:
    """Map IR io section to summary io_operations schema."""
    io_files = ir_data.get("io", {}).get("files", [])

    files_out: List[Dict[str, Any]] = []
    operations: List[str] = []

    for f in io_files:
        name = f.get("name", "UNNAMED")
        role = f.get("role", "UNKNOWN")
        org = f.get("organization", "")
        access = f.get("access_mode", "")

        desc_parts = []
        if org:
            desc_parts.append(org)
        if access:
            desc_parts.append(f"access={access}")
        description = f"{role} file" + (f" ({', '.join(desc_parts)})" if desc_parts else "")

        files_out.append({"name": name, "role": role, "description": description})

        # Collect operations
        if role == "INPUT":
            operations.append(f"READ {name}")
        elif role == "OUTPUT":
            operations.append(f"WRITE {name}")
        elif role == "I-O":
            operations.append(f"READ/WRITE {name}")

    # Also collect statement-level I/O operations
    for op in ["READ", "WRITE", "REWRITE", "DELETE", "START", "OPEN", "CLOSE"]:
        count = stmt_counts.get(op, 0)
        if count and not any(op in o for o in operations):
            operations.append(f"{op} ({count}x)")

    if stmt_counts.get("DISPLAY", 0):
        operations.append(f"DISPLAY ({stmt_counts['DISPLAY']}x)")
    if stmt_counts.get("ACCEPT", 0):
        operations.append(f"ACCEPT ({stmt_counts['ACCEPT']}x)")

    # CICS I/O (SEND, RECEIVE, READ, WRITE) from metadata.dialects.cics
    dialects = ir_data.get("metadata", {}).get("dialects", {})
    cics_commands = dialects.get("cics", {}).get("commands", [])
    if cics_commands:
        cics_io_map = {"CICS_SEND": "CICS SEND", "CICS_RECEIVE": "CICS RECEIVE",
                       "CICS_READ": "CICS READ", "CICS_WRITE": "CICS WRITE"}
        cics_counts: Dict[str, int] = {}
        for cmd in cics_commands:
            ctype = (cmd.get("type") or "").upper()
            if ctype in cics_io_map:
                cics_counts[ctype] = cics_counts.get(ctype, 0) + 1
        for ctype, count in sorted(cics_counts.items()):
            operations.append(f"{cics_io_map[ctype]} ({count}x)")

    return {"files": files_out, "operations": operations}


def _extract_dependencies(
    ir_data: Dict[str, Any],
    dep_graph: Dict[str, Any],
) -> Dict[str, Any]:
    """Extract dependency information from IR and dependency graph."""
    program_name = ir_data.get("program_name", "UNKNOWN")

    # Called programs from dependency graph
    called_programs = dep_graph.get("calls", {}).get(program_name, [])

    # File dependencies from dependency graph
    file_deps = dep_graph.get("files", {}).get(program_name, [])

    # Also extract from IR I/O files
    io_files = ir_data.get("io", {}).get("files", [])
    for f in io_files:
        fname = f.get("name", "")
        if fname and fname not in file_deps:
            file_deps.append(fname)

    # External dependencies (copybooks, DB2, CICS)
    external_deps: List[str] = []
    metadata = ir_data.get("metadata", {})
    _, sql_count = _count_cics_vs_sql(metadata)
    # RCA: Only add DB2 when there is actual SQL; dialects.db2 is set even for CICS-only programs
    if sql_count > 0:
        external_deps.append("DB2")
    if metadata.get("dialects", {}).get("cics"):
        external_deps.append("CICS")

    # Copybook dependencies from dependency graph
    copybook_deps = dep_graph.get("copybook_dependencies", {}).get(program_name, [])
    for cb in copybook_deps:
        external_deps.append(f"COPYBOOK:{cb}")

    return {
        "called_programs": called_programs if isinstance(called_programs, list) else list(called_programs),
        "file_dependencies": file_deps if isinstance(file_deps, list) else list(file_deps),
        "external_dependencies": external_deps,
    }


def _extract_business_logic(
    ir_data: Dict[str, Any],
    stmt_counts: Dict[str, int],
) -> List[str]:
    """Identify key business logic patterns from IR."""
    logic: List[str] = []
    metadata = ir_data.get("metadata", {})

    # Arithmetic patterns
    arithmetic = sum(stmt_counts.get(s, 0) for s in ["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE"])
    if arithmetic > 0:
        logic.append(f"Arithmetic/calculation logic ({arithmetic} operations)")

    # Conditional logic (Issue 8: EVALUATE_BRANCHES; RCA Gap 4: IF_BRANCHES for IF/ELSE IF/ELSE)
    if_branches = stmt_counts.get("IF_BRANCHES", 0)
    if_count = stmt_counts.get("IF", 0)
    eval_branches = stmt_counts.get("EVALUATE_BRANCHES", 0)
    eval_count = stmt_counts.get("EVALUATE", 0)
    conditionals = (if_branches if if_branches else if_count) + (eval_branches if eval_branches else eval_count)
    if conditionals > 0:
        logic.append(f"Conditional/business rule processing ({conditionals} branches)")

    # File I/O patterns
    io_ops = sum(stmt_counts.get(s, 0) for s in ["READ", "WRITE", "REWRITE", "DELETE"])
    if io_ops > 0:
        logic.append(f"File I/O processing ({io_ops} operations)")

    # CICS patterns (check dialects.cics first)
    dialects = metadata.get("dialects", {})
    cics_commands = dialects.get("cics", {}).get("commands", [])
    cics_count = len(cics_commands) if cics_commands else 0
    if cics_count > 0:
        logic.append(f"CICS online transaction processing ({cics_count} commands)")

    # SQL patterns (actual DB2 SQL only; exclude CICS which are in sql_statements but not SQL)
    cics_only, sql_count = _count_cics_vs_sql(metadata)
    if sql_count > 0:
        sql_types = metadata.get("sql_statements", {}).get("types", [])
        sql_only = [t for t in (sql_types if isinstance(sql_types, list) else [])
                    if t and not (t or "").upper().startswith("CICS_")]
        if sql_only:
            for sql_type in sql_only:
                logic.append(f"SQL {sql_type}")
        else:
            logic.append(f"SQL database operations ({sql_count} statements)")

    # Loop/iteration patterns
    perform_count = stmt_counts.get("PERFORM", 0)
    if perform_count > 5:
        logic.append(f"Iterative processing with {perform_count} PERFORM calls")

    # String manipulation
    string_ops = sum(stmt_counts.get(s, 0) for s in ["STRING", "UNSTRING", "INSPECT"])
    if string_ops > 0:
        logic.append(f"String manipulation ({string_ops} operations)")

    # CALL subprogram delegation
    call_count = stmt_counts.get("CALL", 0)
    if call_count > 0:
        logic.append(f"Subprogram delegation ({call_count} CALL statements)")

    # SORT/MERGE
    sort_ops = stmt_counts.get("SORT", 0) + stmt_counts.get("MERGE", 0)
    if sort_ops > 0:
        logic.append(f"Data sorting/merging ({sort_ops} operations)")

    return logic if logic else ["Simple program logic"]


def _assess_complexity(
    ir_data: Dict[str, Any],
    stmt_counts: Dict[str, int],
) -> Dict[str, Any]:
    """Assess program complexity deterministically."""
    records = ir_data.get("data_model", {}).get("records", [])
    paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
    metadata = ir_data.get("metadata", {})
    total_stmts = sum(stmt_counts.values())
    total_fields = sum(len(r.get("fields", [])) for r in records)

    factors: List[str] = []
    score = 0

    # Paragraph count
    if len(paragraphs) > 20:
        factors.append(f"{len(paragraphs)} paragraphs (high)")
        score += 2
    elif len(paragraphs) > 10:
        factors.append(f"{len(paragraphs)} paragraphs (moderate)")
        score += 1

    # Statement count
    if total_stmts > 200:
        factors.append(f"{total_stmts} total statements (high)")
        score += 2
    elif total_stmts > 50:
        factors.append(f"{total_stmts} total statements (moderate)")
        score += 1

    # Data structure complexity
    if total_fields > 100:
        factors.append(f"{total_fields} data fields (high)")
        score += 2
    elif total_fields > 30:
        factors.append(f"{total_fields} data fields (moderate)")
        score += 1

    # Conditional complexity (Issue 8: EVALUATE_BRANCHES; RCA Gap 4: IF_BRANCHES)
    if_branches = stmt_counts.get("IF_BRANCHES", 0)
    if_count = stmt_counts.get("IF", 0)
    eval_branches = stmt_counts.get("EVALUATE_BRANCHES", 0)
    eval_count = stmt_counts.get("EVALUATE", 0)
    conditionals = (if_branches if if_branches else if_count) + (eval_branches if eval_branches else eval_count)
    if conditionals > 15:
        factors.append(f"{conditionals} conditional branches (high)")
        score += 2
    elif conditionals > 5:
        factors.append(f"{conditionals} conditional branches (moderate)")
        score += 1

    # SQL / CICS complexity (split for accurate reporting)
    cics_count, sql_count = _count_cics_vs_sql(metadata)
    if cics_count > 0:
        factors.append(f"{cics_count} CICS commands")
        score += 1
    if sql_count > 10:
        factors.append(f"{sql_count} SQL statements (high)")
        score += 2
    elif sql_count > 0:
        factors.append(f"{sql_count} SQL statements")
        score += 1

    # External calls
    call_count = stmt_counts.get("CALL", 0)
    if call_count > 3:
        factors.append(f"{call_count} external CALL statements")
        score += 1

    # Determine level
    if score >= 6:
        level = "High"
    elif score >= 3:
        level = "Medium"
    else:
        level = "Low"

    if not factors:
        factors.append("Simple program structure")

    return {"level": level, "factors": factors}


def _generate_conversion_notes(
    ir_data: Dict[str, Any],
    stmt_counts: Dict[str, int],
    program_type: str,
) -> List[str]:
    """Generate useful conversion notes."""
    notes: List[str] = []
    metadata = ir_data.get("metadata", {})
    records = ir_data.get("data_model", {}).get("records", [])

    # COMP-3 / packed decimal fields
    comp3_count = 0
    signed_count = 0
    for rec in records:
        for f in rec.get("fields", []):
            fm = f.get("metadata", {})
            if fm.get("is_comp3"):
                comp3_count += 1
            if fm.get("is_signed"):
                signed_count += 1

    if comp3_count:
        notes.append(f"{comp3_count} COMP-3 packed decimal field(s) require BigDecimal mapping in Java")
    if signed_count:
        notes.append(f"{signed_count} signed numeric field(s) need careful sign handling")

    # REDEFINES
    redefines_count = sum(
        1 for rec in records
        for f in rec.get("fields", [])
        if f.get("metadata", {}).get("redefines")
    )
    if redefines_count:
        notes.append(f"{redefines_count} REDEFINES clause(s) - may need union/variant pattern in Java")

    # OCCURS / arrays
    occurs_count = sum(
        1 for rec in records
        for f in rec.get("fields", [])
        if f.get("occurs_max")
    )
    if occurs_count:
        notes.append(f"{occurs_count} OCCURS clause(s) - map to Java arrays or List<>")

    # SQL considerations (only when actual DB2 SQL, not CICS-only)
    _, sql_count = _count_cics_vs_sql(metadata)
    if sql_count:
        notes.append("Embedded SQL requires Spring JDBC or JPA mapping")

    # CICS considerations
    if program_type == "CICS_ONLINE":
        notes.append("CICS online program - map to Spring REST controller or service")

    # GOTO / ALTER (problematic constructs)
    if stmt_counts.get("GO_TO", 0) or stmt_counts.get("GOTO", 0):
        goto_count = stmt_counts.get("GO_TO", 0) + stmt_counts.get("GOTO", 0)
        notes.append(f"{goto_count} GO TO statement(s) - requires control flow restructuring")

    if stmt_counts.get("ALTER", 0):
        notes.append(f"{stmt_counts['ALTER']} ALTER statement(s) - highly dynamic control flow")

    # Level-88 conditions
    condition_count = sum(len(rec.get("conditions", [])) for rec in records)
    if condition_count:
        notes.append(f"{condition_count} level-88 condition name(s) - map to boolean methods or enum")

    # IR quality issues
    quality_report_issues = ir_data.get("ir_quality_report", {}).get("issues", [])
    error_issues = [i for i in quality_report_issues if i.get("severity") == "ERROR"]
    if error_issues:
        notes.append(f"IR has {len(error_issues)} quality error(s) - review before conversion")

    if not notes:
        notes.append("No special conversion considerations identified")

    return notes


# ---------------------------------------------------------------------------
# Minimal Deterministic Blueprint Generator
# ---------------------------------------------------------------------------

def _to_pascal_case(s: str) -> str:
    if not s:
        return ""
    return "".join(word.capitalize() for word in re.split(r'[-_]', s))


def _to_camel_case(s: str) -> str:
    pascal = _to_pascal_case(s)
    return pascal[0].lower() + pascal[1:] if pascal else ""


def _generate_minimal_blueprint(
    ir_data: Dict[str, Any],
    dep_graph: Dict[str, Any],
    program_type: str,
) -> Dict[str, Any]:
    """Generate a minimal deterministic blueprint without LLM calls."""
    program_name = ir_data.get("program_name", "UNKNOWN")
    package_base = program_name.lower().replace('-', '').replace('_', '')
    base_package = f"com.company.{package_base}"

    # Detect artifact type (Issue 2: add SUBPROGRAM)
    artifact_map = {
        "BATCH": "SPRING_BATCH_JOB",
        "DB2_BATCH": "SPRING_BATCH_JOB",
        "CICS_ONLINE": "REST_SERVICE",
        "CLI": "CLI_APP",
        "SUBPROGRAM": "UTILITY_SERVICE",
    }
    artifact_type = artifact_map.get(program_type, "SPRING_BOOT_APP")

    # Map entities from records
    entities: List[Dict[str, Any]] = []
    for record in ir_data.get("data_model", {}).get("records", []):
        if record.get("level") in (1, None):
            rec_name = record.get("name", "UNNAMED")
            fields_mapped = []
            for f in record.get("fields", []):
                fields_mapped.append({
                    "name": f.get("name", "UNNAMED"),
                    "type": f.get("type", "String"),
                    "mapped_from_ir_field": f.get("name", ""),
                })
            # RCA 1.4: Use program-qualified entity name (DatecalcWorkFields) for consistency with unified blueprint
            entity_name = f"{_to_pascal_case(program_name)}{_to_pascal_case(rec_name)}"
            entities.append({
                "name": entity_name,
                "package": f"{base_package}.domain",
                "fields": fields_mapped,
                "mapped_from_record": rec_name,
            })

    # Map service from program
    service_name = _to_pascal_case(program_name)
    if not service_name.endswith("Service"):
        service_name += "Service"

    methods: List[Dict[str, Any]] = []
    for para in ir_data.get("control_flow", {}).get("paragraphs", []):
        para_name = para.get("name", "")
        if para_name:
            methods.append({
                "name": _to_camel_case(para_name),
                "params": [],
                "return_type": "void",
                "mapped_from_paragraph": para_name,
            })

    services = [{
        "name": service_name,
        "package": f"{base_package}.service",
        "methods": methods,
    }]

    # Batch jobs (if applicable)
    batch_jobs: List[Dict[str, Any]] = []
    if artifact_type == "SPRING_BATCH_JOB":
        batch_jobs.append({
            "name": f"{_to_pascal_case(program_name)}Job",
            "steps": ["step1_process"],
        })

    # REST endpoints (if applicable)
    rest_endpoints: List[Dict[str, Any]] = []
    if artifact_type == "REST_SERVICE":
        rest_endpoints.append({
            "controller_name": f"{_to_pascal_case(program_name)}Controller",
            "path": f"/api/{program_name.lower().replace('-', '/')}",
            "method": "POST",
            "handler": _to_camel_case(program_name),
        })

    return {
        "artifact_type": artifact_type,
        "base_package": base_package,
        "packages": {
            "domain": f"{base_package}.domain",
            "batch": f"{base_package}.batch",
            "config": f"{base_package}.config",
            "service": f"{base_package}.service",
            "controller": f"{base_package}.controller",
        },
        "entities": entities,
        "services": services,
        "batch_jobs": batch_jobs,
        "rest_endpoints": rest_endpoints,
        "metadata": {
            "generated_by": "rule_based_summarizer",
            "timestamp": datetime.now().isoformat(),
        },
    }


def _render_summary_markdown(summary: Dict[str, Any]) -> str:
    """Render a program summary dict into human-readable markdown using Jinja2."""
    template = _jinja_env.get_template("program_summary.md.j2")
    return template.render(**summary)


def render_summary_markdown(summary: Dict[str, Any]) -> str:
    """
    Render a program summary dict into markdown. Public for use by summary_purpose_aligner.
    RCA-1: Ensures .md stays in sync with .json after purpose alignment.
    """
    return _render_summary_markdown(summary)


def _polish_with_llm(
    md_content: str,
    program_name: str,
    timeout_seconds: float = 15.0,
) -> Optional[Dict[str, str]]:
    """
    Send the rendered markdown to a fast LLM to get natural-language
    Purpose and Overview paragraphs.

    Returns {"purpose": "...", "overview": "..."} on success, None on failure/timeout.
    Non-blocking: caller should treat this as best-effort.
    """
    import concurrent.futures

    _POLISH_PROMPT = (
        "You are a COBOL modernization expert. Below is a structured summary of a COBOL program "
        "extracted from its IR (Intermediate Representation). "
        "Write exactly two sections:\n\n"
        "1. **Purpose** — A single concise sentence describing what this program does.\n"
        "2. **Overview** — A detailed paragraph (4-8 sentences) explaining the program's "
        "structure, data flow, key business logic, external dependencies, and any notable "
        "conversion considerations.\n\n"
        "Respond ONLY with valid JSON: {\"purpose\": \"...\", \"overview\": \"...\"}\n"
        "Do NOT include markdown fences or any other text.\n\n"
        "--- PROGRAM SUMMARY ---\n"
    )

    try:
        from llm_config import get_llm
        from langchain_core.messages import HumanMessage

        llm = get_llm(fast=True)

        prompt = _POLISH_PROMPT + md_content

        # Run with a hard timeout so we never block the pipeline
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(llm.invoke, [HumanMessage(content=prompt)])
            response = future.result(timeout=timeout_seconds)

        # Parse response
        text = response.content.strip()
        # Strip markdown fences if present
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)

        result = json.loads(text)
        if "purpose" in result and "overview" in result:
            return result
        return None

    except concurrent.futures.TimeoutError:
        print(f"[WARN] LLM polish timed out for {program_name} (>{timeout_seconds}s)")
        return None
    except Exception as e:
        print(f"[WARN] LLM polish failed for {program_name}: {e}")
        return None


# ---------------------------------------------------------------------------
# Main Entry Point
# ---------------------------------------------------------------------------

def rule_based_summarize_cobol_program(
    ir_file_path: Path,
    dependency_graph_file_path: Path,
    cobol_code: str,  # accepted for interface compatibility; rule-based extraction uses IR only
    output_dir: Path,
    project_name: str,
    generate_code: bool = False,  # accepted for interface compatibility; not used in rule-based mode
    conversion_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Summarize a COBOL program using deterministic rule-based extraction from IR.

    Drop-in replacement for summarize_cobol_program() but without any LLM calls.
    Produces the same output schema (summary, blueprint, enhanced dependency graph).

    Typical execution time: <100ms per program (vs 10-30s with LLM).
    """
    start_time = time.time()

    # ------------------------------------------------------------------
    # 1. Load IR and dependency graph
    # ------------------------------------------------------------------
    try:
        with open(ir_file_path, 'r', encoding='utf-8') as f:
            ir_data = json.load(f)
    except Exception as e:
        return {"success": False, "error": f"Failed to load IR: {e}"}

    try:
        with open(dependency_graph_file_path, 'r', encoding='utf-8') as f:
            dep_graph = json.load(f)
    except Exception as e:
        return {"success": False, "error": f"Failed to load dependency graph: {e}"}

    # Load project-level dependency graph for subprogram detection (Issue 2, RCA Gap 3)
    project_dep_graph: Optional[Dict[str, Any]] = None
    project_dep_path = dependency_graph_file_path.parent.parent.parent / "project_dependency_graph.json"
    if project_dep_path.exists():
        try:
            with open(project_dep_path, 'r', encoding='utf-8') as f:
                project_dep_graph = json.load(f)
        except Exception:
            pass

    # RCA Gap 3 / RCA 1.2: Load classification report for purpose fallback (Subprograms)
    classification_override: Optional[Dict[str, Any]] = None
    # Try multiple path layouts: .../analysis/classification_report.json or .../analysis/analysis/../classification_report.json
    for base in (dependency_graph_file_path.parent.parent.parent.parent, dependency_graph_file_path.parent.parent.parent):
        classification_path = base / "classification_report.json"
        if classification_path.exists():
            try:
                with open(classification_path, 'r', encoding='utf-8') as f:
                    classification_override = json.load(f)
            except Exception:
                pass
            break

    program_name = ir_data.get("program_name", "UNKNOWN")

    # ------------------------------------------------------------------
    # 2. Build summary deterministically
    # ------------------------------------------------------------------
    stmt_counts = _count_statement_types(ir_data)
    program_type = _detect_program_type(ir_data, stmt_counts, dep_graph, project_dep_graph)

    summary: Dict[str, Any] = {
        "program_name": program_name,
        "purpose": _extract_purpose(ir_data, dep_graph, program_type, stmt_counts, classification_override),
        "overview": _extract_overview(ir_data, dep_graph, program_type, stmt_counts),
        "data_structures": _extract_data_structures(ir_data),
        "control_flow": _extract_control_flow(ir_data),
        "io_operations": _extract_io_operations(ir_data, stmt_counts),
        "dependencies": _extract_dependencies(ir_data, dep_graph),
        "key_business_logic": _extract_business_logic(ir_data, stmt_counts),
        "complexity": _assess_complexity(ir_data, stmt_counts),
        "conversion_notes": _generate_conversion_notes(ir_data, stmt_counts, program_type),
        "metadata": {
            "conversion_id": conversion_id,
            "generated_at": datetime.now().isoformat(),
            "generator": "rule_based_summarizer",
            "project_name": project_name,
            "processing_time": 0,  # updated below
        },
    }

    # Validate against schema
    is_valid, validation_errors = validate_program_summary(summary)
    if not is_valid:
        print(f"[WARN] Rule-based summary validation warnings: {validation_errors}")
        # Continue anyway - the summary is still useful

    # ------------------------------------------------------------------
    # 3. Save summary
    # ------------------------------------------------------------------
    output_dir.mkdir(parents=True, exist_ok=True)
    program_name_for_file = (program_name or project_name or "program").strip().upper() or project_name
    summary_path = output_dir / f"{program_name_for_file}_program_summary.json"

    summary["metadata"]["processing_time"] = round(time.time() - start_time, 4)
    if conversion_id:
        summary["metadata"]["conversion_id"] = conversion_id
        summary["metadata"]["stage"] = 3
        summary["metadata"]["timestamp"] = datetime.now().isoformat()

    with open(summary_path, 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    # 3b. Render human-readable markdown summary
    md_path = output_dir / f"{program_name_for_file}_program_summary.md"
    md_content = None
    try:
        md_content = _render_summary_markdown(summary)
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(md_content)
    except Exception as e:
        print(f"[WARN] Markdown summary rendering failed: {e}")
        md_path = None

    # 3c. Optional LLM polish — DEFERRED to batch post-processing.
    #     Instead of calling LLM per-file inside the thread pool (which adds ~4s per file
    #     and blocks ANTLR threads), we save the markdown content and let the batch
    #     orchestrator run all LLM polish calls in parallel after Stage 2 completes.
    #     This saves ~180s for 44 files by not blocking parse threads.
    summary["metadata"]["_md_content_for_polish"] = md_content if md_content else None
    summary["metadata"]["_summary_path"] = str(summary_path)
    summary["metadata"]["_md_path"] = str(md_path) if md_path else None

    # ------------------------------------------------------------------
    # 4. Generate minimal deterministic blueprint
    # ------------------------------------------------------------------
    blueprint = _generate_minimal_blueprint(ir_data, dep_graph, program_type)
    blueprint_path = output_dir / "blueprint.json"

    with open(blueprint_path, 'w', encoding='utf-8') as f:
        json.dump(blueprint, f, indent=2, ensure_ascii=False)

    # ------------------------------------------------------------------
    # 5. Enhance dependency graph (reuse existing rule-based function)
    # ------------------------------------------------------------------
    try:
        from core.dependency_graph_utils import enhance_dependency_graph
        enhanced_graph = enhance_dependency_graph(
            ir_data=ir_data,
            dep_graph=dep_graph,
            summary=summary,
            output_dir=output_dir,
            project_name=project_name,
        )
    except Exception as e:
        print(f"[WARN] Dependency graph enhancement failed: {e}")
        enhanced_graph = dep_graph

    processing_time = time.time() - start_time

    return {
        "success": True,
        "summary": summary,
        "summary_path": str(summary_path),
        "summary_md_path": str(md_path) if md_path else None,
        "blueprint": blueprint,
        "blueprint_path": str(blueprint_path),
        "java_source_files": None,
        "saved_java_files": [],
        "enhanced_dependency_graph": enhanced_graph,
        "enhanced_graph_path": str(output_dir / "dependency_graph.json"),
        "processing_time": processing_time,
    }


# ---------------------------------------------------------------------------
# Batch LLM polish — runs AFTER all files are parsed/summarized
# ---------------------------------------------------------------------------

def batch_polish_summaries(output_dir: Path, max_workers: int = 8) -> int:
    """
    Post-processing step: run LLM polish on all program summaries in parallel.
    
    Called by the batch orchestrator after Stage 2 completes, so LLM calls
    don't block ANTLR parsing threads.
    
    Args:
        output_dir: Project output directory (contains analysis/analysis/batch_*/summary/)
        max_workers: Number of parallel LLM calls
        
    Returns:
        Number of summaries successfully polished
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    analysis_dir = output_dir / "analysis" / "analysis"
    if not analysis_dir.exists():
        return 0
    
    # Find all program summary JSON files
    summary_files = list(analysis_dir.glob("batch_*/summary/*_program_summary.json"))
    if not summary_files:
        return 0
    
    def _polish_one(summary_path: Path) -> bool:
        """Polish a single summary file with LLM."""
        try:
            with open(summary_path, 'r', encoding='utf-8') as f:
                summary = json.load(f)
            
            # Skip if already polished
            if summary.get("metadata", {}).get("llm_polished"):
                return True
            
            # Get deferred markdown content or re-render
            md_content = summary.get("metadata", {}).get("_md_content_for_polish")
            if not md_content:
                try:
                    md_content = _render_summary_markdown(summary)
                except Exception:
                    return False
            
            program_name = summary.get("program_name", "UNKNOWN")
            polished = _polish_with_llm(md_content, program_name)
            if not polished:
                return False
            
            # Update summary with polished content
            summary["purpose"] = polished["purpose"]
            summary["overview"] = polished["overview"]
            summary["metadata"]["llm_polished"] = True
            # Clean up deferred fields
            summary["metadata"].pop("_md_content_for_polish", None)
            summary["metadata"].pop("_summary_path", None)
            summary["metadata"].pop("_md_path", None)
            
            # Save updated JSON
            with open(summary_path, 'w', encoding='utf-8') as f:
                json.dump(summary, f, indent=2, ensure_ascii=False)
            
            # Re-render markdown
            md_path_str = summary.get("metadata", {}).get("_md_path")
            if not md_path_str:
                md_path_str = str(summary_path).replace("_program_summary.json", "_program_summary.md")
            try:
                md_content = _render_summary_markdown(summary)
                with open(md_path_str, 'w', encoding='utf-8') as f:
                    f.write(md_content)
            except Exception:
                pass
            
            return True
        except Exception as e:
            print(f"[WARN] Batch polish failed for {summary_path.name}: {e}")
            return False
    
    polished_count = 0
    workers = min(len(summary_files), max_workers)
    
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(_polish_one, sf): sf for sf in summary_files}
            for future in as_completed(futures):
                try:
                    if future.result():
                        polished_count += 1
                except Exception:
                    pass
    else:
        for sf in summary_files:
            if _polish_one(sf):
                polished_count += 1
    
    return polished_count
