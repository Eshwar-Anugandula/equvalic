"""
Optional SQLGlot-based enrichment for extracted SQL.

Tier 2 of SQL analysis: when sqlglot is available, parses raw SQL to extract
columns, joins, WHERE clause, aggregations, and subqueries. Used to augment
the regex-based extractor output for metadata.dialects.db2 (SqlIR).

If sqlglot is not installed or parsing fails, returns None so the pipeline
falls back to regex-only metadata.
"""
from __future__ import annotations
import re
from typing import Any, Dict, List, Optional

from utils.system_logging import SystemLogger

logger = SystemLogger("core.sql_glot_enricher")

_SQLGLOT_AVAILABLE = False
_exp = None
try:
    import sqlglot
    from sqlglot import exp as _exp_module
    _exp = _exp_module
    _SQLGLOT_AVAILABLE = True
except ImportError:
    _exp = None


def is_available() -> bool:
    """Return True if sqlglot is installed and enrichment can run."""
    return _SQLGLOT_AVAILABLE


def _normalize_for_sqlglot(sql_text: str) -> str:
    """
    Replace COBOL host variables (:VAR) with placeholders so sqlglot can parse.
    Hyphens in identifiers break sqlglot; use __hv_VAR.
    """
    def repl(match: re.Match) -> str:
        name = match.group(1)
        safe = name.replace("-", "_")
        return f"__hv_{safe}"
    return re.sub(r":([A-Za-z][A-Za-z0-9\-_]*)", repl, sql_text)


def enrich_sql_statement(
    sql_text: str,
    sql_type: str,
    dialect: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Parse SQL with sqlglot and extract structured metadata.

    Args:
        sql_text: Raw SQL (may contain :host-variables).
        sql_type: Statement type hint (SELECT, INSERT, etc.).
        dialect: sqlglot dialect name (e.g. "db2"); None for generic (recommended for reliability).

    Returns:
        Dict with keys: tables, columns, joins, where_clause, aggregations,
        subqueries, cursor_info (for DECLARE CURSOR), or None if parse fails.
    """
    if not _SQLGLOT_AVAILABLE:
        return None

    normalized = _normalize_for_sqlglot(sql_text)
    try:
        parsed = sqlglot.parse(normalized, dialect=dialect if dialect else None)
    except Exception as e:
        logger.debug(f"sqlglot parse failed: {e}")
        return None

    if not parsed or len(parsed) == 0:
        return None

    out: Dict[str, Any] = {
        "tables": [],
        "columns": [],
        "joins": [],
        "where_clause": None,
        "where_columns": [],
        "aggregations": [],
        "subqueries": [],
        "cursor_info": None,
    }

    exp = _exp
    for statement in parsed:
        if not statement or not exp:
            continue
        if isinstance(statement, exp.Select):
            _extract_select(statement, out, exp)
        elif isinstance(statement, exp.Insert):
            _extract_insert(statement, out, exp)
        elif isinstance(statement, exp.Update):
            _extract_update(statement, out, exp)
        elif isinstance(statement, exp.Delete):
            _extract_delete(statement, out, exp)
    # DECLARE CURSOR is often not a standard SELECT node; parse via regex
    if "DECLARE" in normalized.upper() and "CURSOR" in normalized.upper():
        _extract_declare_cursor_regex(normalized, out)

    return out


def _collect_where_columns(where_node: Any, exp: Any) -> List[str]:
    """Extract individual column names from a WHERE clause AST node.

    Walks all Column references within the WHERE expression, handling
    compound conditions (AND/OR) by collecting every column reference.
    Table aliases are stripped (e.g., ``t.COL1`` → ``COL1``).
    Host-variable placeholders (``__hv_*``) are excluded.

    Returns:
        Deduplicated list of column names preserving first-seen order.
    """
    if not where_node or not exp:
        return []
    this = getattr(where_node, "this", None)
    if not this:
        return []
    seen: Dict[str, None] = {}
    for col in this.find_all(exp.Column):
        name = getattr(col, "name", None)
        if name and not str(name).startswith("__hv_"):
            col_name = str(name)
            if col_name not in seen:
                seen[col_name] = None
    return list(seen.keys())


def _extract_select(sel: Any, out: Dict[str, Any], exp: Any) -> None:
    """Extract tables, columns, joins, WHERE from a SELECT AST."""
    # Tables (FROM + JOINs)
    for table in sel.find_all(exp.Table):
        name = getattr(table, "name", None)
        if name and not str(name).startswith("__hv_"):
            out["tables"].append(str(name))
    out["tables"] = list(dict.fromkeys(out["tables"]))

    # Columns (SELECT list)
    for col in getattr(sel, "expressions", []) or []:
        if exp and isinstance(col, exp.Alias):
            col = getattr(col, "this", col)
        if exp and isinstance(col, exp.Column):
            tbl = getattr(col, "table", None)
            if not tbl or str(tbl).startswith("__hv_"):
                out["columns"].append(getattr(col, "name", "") or "")
        else:
            sql = col.sql() if hasattr(col, "sql") else str(col)
            if sql and not sql.startswith("__hv_"):
                out["columns"].append(sql)

    # JOINs (explicit structure)
    for join in sel.find_all(exp.Join):
        jtable = getattr(join, "this", None)
        if jtable and isinstance(jtable, exp.Table):
            name = getattr(jtable, "name", None)
            if name:
                out["joins"].append({"table": str(name), "kind": getattr(join, "side", None) or "INNER"})

    # WHERE
    where = sel.find(exp.Where)
    if where:
        w = getattr(where, "this", None)
        out["where_clause"] = w.sql() if w and hasattr(w, "sql") else None

    # WHERE columns (R3, R1.1)
    where_cols = _collect_where_columns(sel.find(exp.Where), exp)
    out["where_columns"].extend(where_cols)

    # Aggregations
    for agg in sel.find_all(exp.AggFunc):
        out["aggregations"].append(agg.sql())


def _extract_insert(ins: Any, out: Dict[str, Any], exp: Any) -> None:
    """Extract target table and optionally columns from INSERT."""
    this = getattr(ins, "this", None)
    if this and isinstance(this, exp.Table):
        name = getattr(this, "name", None)
        if name:
            out["tables"].append(str(name))
    for expr in ins.find_all(exp.Column):
        name = getattr(expr, "name", None)
        if name and not str(name).startswith("__hv_"):
            out["columns"].append(str(name))


def _extract_update(upd: Any, out: Dict[str, Any], exp: Any) -> None:
    """Extract table and WHERE from UPDATE."""
    for table in upd.find_all(exp.Table):
        name = getattr(table, "name", None)
        if name:
            out["tables"].append(str(name))
    where = upd.find(exp.Where)
    if where:
        w = getattr(where, "this", None)
        out["where_clause"] = w.sql() if w and hasattr(w, "sql") else None

    # WHERE columns (R3, R1.1)
    where_cols = _collect_where_columns(upd.find(exp.Where), exp)
    out["where_columns"].extend(where_cols)


def _extract_delete(del_: Any, out: Dict[str, Any], exp: Any) -> None:
    """Extract table and WHERE from DELETE."""
    for table in del_.find_all(exp.Table):
        name = getattr(table, "name", None)
        if name:
            out["tables"].append(str(name))
    where = del_.find(exp.Where)
    if where:
        w = getattr(where, "this", None)
        out["where_clause"] = w.sql() if w and hasattr(w, "sql") else None

    # WHERE columns (R3, R1.1)
    where_cols = _collect_where_columns(del_.find(exp.Where), exp)
    out["where_columns"].extend(where_cols)


def _extract_declare_cursor_regex(normalized_sql: str, out: Dict[str, Any]) -> None:
    """Extract cursor name and SELECT from DECLARE cursor-name CURSOR FOR SELECT..."""
    try:
        m = re.search(
            r"DECLARE\s+(\w+)\s+CURSOR\s+FOR\s+(.+)",
            normalized_sql,
            re.IGNORECASE | re.DOTALL,
        )
        if m:
            cursor_name = m.group(1)
            select_sql = m.group(2).strip()
            out["cursor_info"] = {
                "cursor_name": cursor_name,
                "select_sql": select_sql,
            }
    except Exception:
        pass
