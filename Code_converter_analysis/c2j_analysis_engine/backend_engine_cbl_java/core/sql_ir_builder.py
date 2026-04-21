"""
Build SqlIR (advanced_ir_models) from sql_extractor output.

Converts flat SQLStatement results from core.sql_extractor into SqlIR with
HostVariable, CursorDefinition, TransactionBlock. Optionally merges
SQLGlot enrichment (columns, joins, where_clause). Emits a JSON-serializable
dict for metadata.dialects.db2.
"""
from __future__ import annotations
from dataclasses import asdict, is_dataclass
from enum import Enum
from typing import Any, Dict, List, Optional

from core.sql_extractor import SQLStatement
from core.advanced_ir_models import (
    SqlIR,
    SqlStatement as AdvSqlStatement,
    SqlStatementType,
    HostVariable,
    HostVariableUsage,
    CursorDefinition,
    TransactionBlock,
    ErrorHandling,
)
from utils.system_logging import SystemLogger

logger = SystemLogger("core.sql_ir_builder")

# Optional SQLGlot enrichment
try:
    from core.sql_glot_enricher import enrich_sql_statement, is_available as sqlglot_available
except ImportError:
    def sqlglot_available() -> bool:
        return False
    def enrich_sql_statement(*args: Any, **kwargs: Any) -> Optional[Dict[str, Any]]:
        return None


def _sql_type_to_enum(st: str) -> SqlStatementType:
    """Map extractor sql_type string to SqlStatementType."""
    u = (st or "").upper()
    if u == "SELECT":
        return SqlStatementType.SELECT
    if u == "INSERT":
        return SqlStatementType.INSERT
    if u == "UPDATE":
        return SqlStatementType.UPDATE
    if u == "DELETE":
        return SqlStatementType.DELETE
    if u == "DECLARE":
        return SqlStatementType.DECLARE_CURSOR
    if u == "OPEN":
        return SqlStatementType.OPEN_CURSOR
    if u == "FETCH":
        return SqlStatementType.FETCH
    if u == "CLOSE":
        return SqlStatementType.CLOSE_CURSOR
    if u == "COMMIT":
        return SqlStatementType.COMMIT
    if u == "ROLLBACK":
        return SqlStatementType.ROLLBACK
    if u == "INCLUDE":
        return SqlStatementType.INCLUDE
    if u == "WHENEVER":
        return SqlStatementType.WHENEVER
    if "EXECUTE" in u and "IMMEDIATE" in u:
        return SqlStatementType.EXECUTE_IMMEDIATE
    if u == "PREPARE":
        return SqlStatementType.PREPARE
    return SqlStatementType.SELECT  # fallback


def _infer_host_var_usage(sql_type: str, var_name: str, sql_text: str) -> HostVariableUsage:
    """Infer INPUT/OUTPUT/INDICATOR from statement type and context."""
    sql_upper = sql_text.upper()
    var_upper = var_name.upper().replace("-", "_")
    pattern = f":{var_upper}" if ":" in var_name else f":{var_upper}"
    if "INTO" in sql_upper and pattern in sql_upper:
        # INTO :var -> output
        into_pos = sql_upper.find("INTO")
        var_pos = sql_upper.find(pattern)
        if var_pos > into_pos:
            return HostVariableUsage.OUTPUT
    if sql_type in ("SELECT", "FETCH", "INSERT"):
        # SELECT/FETCH INTO, INSERT VALUES - mix of in/out
        if "INTO" in sql_upper and pattern in sql_upper:
            return HostVariableUsage.OUTPUT
    return HostVariableUsage.INPUT


def _build_host_variables(
    simple: SQLStatement,
) -> List[HostVariable]:
    """Build list of HostVariable from extractor host_variables + indicator_variables."""
    result: List[HostVariable] = []
    indicators = simple.indicator_variables or {}
    for name in simple.host_variables or []:
        usage = _infer_host_var_usage(simple.sql_type, name, simple.original_sql)
        indicator = indicators.get(name)
        hv = HostVariable(
            cobol_name=name,
            usage=usage,
            indicator_variable=indicator,
            nullable=bool(indicator),
        )
        result.append(hv)
    return result


def _normalize_for_compare(name: str) -> str:
    """Normalize identifier for conflict comparison (case-insensitive)."""
    return (name or "").strip().upper()


def _reconcile_tables_and_columns(
    simple: SQLStatement,
    sql_glot_meta: Dict[str, Any],
    metadata: Dict[str, Any],
) -> None:
    """
    Reconcile extractor vs SQLGlot when both exist to avoid silent contradictions.
    Policy:
    - Tables: prefer extractor (COBOL/DB2-aware); if SQLGlot disagrees, record both and set conflict flag.
    - Columns: prefer SQLGlot when present (richer); if extractor has columns and they disagree, record conflict.
    """
    extractor_tables = [t for t in (simple.tables or [])]
    sqlglot_tables = list(sql_glot_meta.get("tables") or [])
    extractor_cols = list(simple.columns or [])
    sqlglot_cols = list(sql_glot_meta.get("columns") or [])

    set_ext_t = set(_normalize_for_compare(t) for t in extractor_tables)
    set_sg_t = set(_normalize_for_compare(t) for t in sqlglot_tables)
    set_ext_c = set(_normalize_for_compare(c) for c in extractor_cols)
    set_sg_c = set(_normalize_for_compare(c) for c in sqlglot_cols)

    tables_conflict = bool(set_ext_t != set_sg_t and set_ext_t and set_sg_t)
    columns_conflict = bool(set_ext_c != set_sg_c and set_ext_c and set_sg_c)

    # Tables: prefer extractor; expose SQLGlot for comparison if conflict
    metadata["tables"] = extractor_tables if extractor_tables else sqlglot_tables
    if tables_conflict:
        metadata["reconciliation"] = metadata.get("reconciliation") or {}
        metadata["reconciliation"]["tables_conflict"] = True
        metadata["reconciliation"]["tables_source"] = "extractor"
        metadata["reconciliation"]["sqlglot_tables"] = sqlglot_tables

    # Columns: prefer SQLGlot when present (more accurate); else extractor
    if sqlglot_cols:
        metadata["columns"] = sql_glot_meta["columns"]
        if columns_conflict:
            metadata["reconciliation"] = metadata.get("reconciliation") or {}
            metadata["reconciliation"]["columns_conflict"] = True
            metadata["reconciliation"]["columns_source"] = "sqlglot"
            metadata["reconciliation"]["extractor_columns"] = extractor_cols
    elif extractor_cols:
        metadata["columns"] = extractor_cols


def _build_adv_statement(
    simple: SQLStatement,
    line_num: int,
    sql_glot_meta: Optional[Dict[str, Any]] = None,
) -> AdvSqlStatement:
    """Build advanced SqlStatement from extractor output and optional SQLGlot dict.
    When both extractor and SQLGlot data exist, reconciliation avoids silent contradictions
    (see _reconcile_tables_and_columns)."""
    stype = _sql_type_to_enum(simple.sql_type)
    host_vars = _build_host_variables(simple)
    cursor_name: Optional[str] = None
    if simple.sql_type and simple.sql_type.upper() in ("DECLARE", "OPEN", "FETCH", "CLOSE"):
        pass
    metadata: Dict[str, Any] = {}
    if sql_glot_meta:
        _reconcile_tables_and_columns(simple, sql_glot_meta, metadata)
        if sql_glot_meta.get("joins"):
            metadata["joins"] = sql_glot_meta["joins"]
        if sql_glot_meta.get("where_clause") is not None:
            metadata["where_clause"] = sql_glot_meta["where_clause"]
        if sql_glot_meta.get("aggregations"):
            metadata["aggregations"] = sql_glot_meta["aggregations"]
        if sql_glot_meta.get("cursor_info"):
            metadata["cursor_info"] = sql_glot_meta["cursor_info"]
            cursor_name = sql_glot_meta["cursor_info"].get("cursor_name")
    else:
        # No SQLGlot: use extractor only
        if simple.tables:
            metadata["tables"] = simple.tables
        if simple.columns:
            metadata["columns"] = simple.columns
    return AdvSqlStatement(
        sql_type=stype,
        sql_text=simple.original_sql,
        host_variables=host_vars,
        cursor_name=cursor_name,
        line_number=line_num,
        metadata=metadata,
    )


def _extract_cursor_name_from_declare(sql_text: str) -> Optional[str]:
    """Extract cursor name from DECLARE cursor-name CURSOR."""
    import re
    m = re.search(r"DECLARE\s+([A-Za-z][A-Za-z0-9\-_]*)\s+CURSOR", sql_text, re.IGNORECASE)
    return m.group(1) if m else None


def build_sql_ir_from_extractor_output(
    sql_statements: Dict[int, SQLStatement],
    use_sqlglot: bool = True,
) -> SqlIR:
    """
    Build SqlIR from extractor output (and optionally SQLGlot enrichment).

    Args:
        sql_statements: Map line_number -> SQLStatement from sql_extractor.
        use_sqlglot: If True and sqlglot is available, enrich each statement.

    Returns:
        SqlIR with statements, cursors, transactions, all_host_variables.
    """
    statements: List[AdvSqlStatement] = []
    cursor_defs: List[CursorDefinition] = []
    all_host_vars: List[HostVariable] = []
    seen_hv: set = set()

    # Sort by line for deterministic order
    for line in sorted(sql_statements.keys()):
        simple = sql_statements[line]
        if simple.sql_type and simple.sql_type.upper() in ("INCLUDE", "WHENEVER"):
            continue  # Skip directives for statement list; could add to error_handling later
        sql_glot_meta: Optional[Dict[str, Any]] = None
        if use_sqlglot and sqlglot_available():
            try:
                sql_glot_meta = enrich_sql_statement(
                    simple.original_sql,
                    simple.sql_type or "",
                )
            except Exception as e:
                logger.debug(f"SQLGlot enrich failed for line {line}: {e}")
        adv = _build_adv_statement(simple, line, sql_glot_meta)
        statements.append(adv)
        for hv in adv.host_variables:
            if hv.cobol_name not in seen_hv:
                all_host_vars.append(hv)
                seen_hv.add(hv.cobol_name)
        # DECLARE CURSOR -> CursorDefinition
        if (simple.sql_type or "").upper() == "DECLARE" and "CURSOR" in (simple.original_sql or "").upper():
            cname = _extract_cursor_name_from_declare(simple.original_sql) or adv.cursor_name
            if cname:
                # Select part: use a minimal SqlStatement for the SELECT inside
                select_meta = (sql_glot_meta or {}).get("cursor_info") if sql_glot_meta else None
                select_sql = select_meta.get("select_sql", simple.original_sql) if select_meta else simple.original_sql
                select_stmt = AdvSqlStatement(
                    sql_type=SqlStatementType.SELECT,
                    sql_text=select_sql or "",
                    host_variables=adv.host_variables,
                    line_number=line,
                )
                cursor_defs.append(CursorDefinition(cursor_name=cname, select_statement=select_stmt))

    # Transaction blocks: group statements between COMMIT/ROLLBACK
    transactions: List[TransactionBlock] = []
    current_block: List[AdvSqlStatement] = []
    commit_stmt: Optional[AdvSqlStatement] = None
    rollback_stmt: Optional[AdvSqlStatement] = None
    for s in statements:
        if s.sql_type == SqlStatementType.COMMIT:
            commit_stmt = s
            if current_block or commit_stmt:
                transactions.append(TransactionBlock(
                    statements=list(current_block),
                    commit_statement=commit_stmt,
                    rollback_statement=rollback_stmt,
                ))
            current_block = []
            commit_stmt = None
            rollback_stmt = None
        elif s.sql_type == SqlStatementType.ROLLBACK:
            rollback_stmt = s
            if current_block or rollback_stmt:
                transactions.append(TransactionBlock(
                    statements=list(current_block),
                    commit_statement=commit_stmt,
                    rollback_statement=rollback_stmt,
                ))
            current_block = []
            commit_stmt = None
            rollback_stmt = None
        else:
            current_block.append(s)
    if current_block:
        transactions.append(TransactionBlock(
            statements=current_block,
            commit_statement=commit_stmt,
            rollback_statement=rollback_stmt,
        ))

    return SqlIR(
        statements=statements,
        cursors=cursor_defs,
        transactions=transactions,
        error_handling=ErrorHandling(),
        all_host_variables=all_host_vars,
        includes=[],
        metadata={"source": "sql_ir_builder", "sqlglot_used": use_sqlglot and sqlglot_available()},
    )


def _to_serializable(obj: Any) -> Any:
    """Convert dataclass/Enum to JSON-serializable dict or value."""
    if obj is None:
        return None
    if isinstance(obj, Enum):
        return obj.value
    if is_dataclass(obj) and not isinstance(obj, type):
        return {k: _to_serializable(getattr(obj, k)) for k in obj.__dataclass_fields__}
    if isinstance(obj, dict):
        return {k: _to_serializable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_serializable(x) for x in obj]
    return obj


def sql_ir_to_dict(sql_ir: SqlIR) -> Dict[str, Any]:
    """Serialize SqlIR to a JSON-serializable dict for metadata.dialects.db2."""
    return _to_serializable(sql_ir)
