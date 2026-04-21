"""
DB2 DDL Inference from IR

Infers table/column info from EXEC SQL in IR when no DDL files are provided.
Populates db2_ddl.json with inferred schema for downstream consumption.
"""
import json
import re
from pathlib import Path
from typing import Dict, Any, List, Optional

from utils.system_logging import SystemLogger

logger = SystemLogger("services.db2_ddl_inference")


def _load_is_plausible_db2_table_name():
    """Resolve workspace ``shared/sql_table_inference.py`` (local ``shared`` package shadows repo shared)."""
    try:
        from shared.sql_table_inference import is_plausible_db2_table_name as fn

        if callable(fn):
            return fn
    except ImportError:
        pass
    import importlib.util as _ilu

    ws = Path(__file__).resolve().parents[4] / "shared" / "sql_table_inference.py"
    if not ws.is_file():
        ws = Path(__file__).resolve().parents[5] / "shared" / "sql_table_inference.py"
    if not ws.is_file():

        def _fallback(name: str) -> bool:
            n = (name or "").strip()
            return len(n) >= 2 and n.upper() not in {"OF", "AS", "ON", "OR", "AND", "IS", "IN"}

        return _fallback
    spec = _ilu.spec_from_file_location("_ws_sql_table_inference", ws)
    mod = _ilu.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return getattr(mod, "is_plausible_db2_table_name")


is_plausible_db2_table_name = _load_is_plausible_db2_table_name()

# Patterns for column extraction from SQL (best-effort)
RE_SELECT_COLS = re.compile(r"SELECT\s+(?:DISTINCT\s+)?([\w\s,\.\*]+?)\s+FROM", re.IGNORECASE | re.DOTALL)
RE_INSERT_COLS = re.compile(r"INSERT\s+INTO\s+[\w\.]+\s*\(\s*([^)]+)\s*\)", re.IGNORECASE)
# RCA #3: WHERE clause columns (e.g. WHERE CUSTOMER_ID = :SQL-CUSTOMER-ID)
RE_WHERE_COL_EQ_HOST = re.compile(
    r"WHERE\s+.*?\b([A-Z_][A-Z0-9_]*)\s*=\s*:[A-Z0-9\-]+",
    re.IGNORECASE | re.DOTALL
)
RE_WHERE_PAIRS = re.compile(
    r"\b([A-Z_][A-Z0-9_]*)\s*=\s*:([A-Za-z0-9\-]+)",
    re.IGNORECASE
)
# RCA-4: INSERT VALUES host vars for PIC-based type inference
RE_INSERT_VALUES = re.compile(r"VALUES\s*\(\s*(.+?)\s*\)", re.IGNORECASE | re.DOTALL)
RE_HOST_VAR = re.compile(r":([A-Za-z0-9\-]+)")


def _normalize_col_name(name: str) -> str:
    """Strip : prefix and return if valid (alphanumeric + underscore)."""
    s = (name or "").strip().lstrip(":")
    if not s or not re.match(r"^[\w\-]+$", s):
        return ""
    if s.upper().startswith("SQL-") or ":" in (name or ""):
        return ""
    return s


def _pic_to_sql_type(pic: str) -> str:
    """
    RCA #3: Map COBOL PIC to SQL type.
    X(n) -> VARCHAR(n), 9(n) -> NUMERIC(n), S9(n)V99 -> DECIMAL(n+2,2), etc.
    """
    if not pic:
        return "VARCHAR(255)"
    p = re.sub(r"\s+", "", (pic or "").upper())
    # S9(n)V9(m) -> DECIMAL
    m = re.search(r"S?9\((\d+)\)V9?\(?(\d+)\)?", p)
    if m:
        i, d = int(m.group(1)), int(m.group(2))
        return f"DECIMAL({i + d},{d})"
    # 9(n) or S9(n)
    m = re.search(r"S?9\((\d+)\)", p)
    if m:
        return f"NUMERIC({m.group(1)})"
    # X(n)
    m = re.search(r"X\((\d+)\)", p)
    if m:
        return f"VARCHAR({m.group(1)})"
    # COMP-3, 9(n) COMP-3 -> DECIMAL
    if "COMP" in p:
        m = re.search(r"9\((\d+)\)", p)
        return f"DECIMAL({m.group(1)},0)" if m else "DECIMAL(18,0)"
    return "VARCHAR(255)"


def _get_host_var_pic(ir_data: Dict[str, Any], host_var_cobol: str) -> Optional[str]:
    """Look up host variable in IR data_model and return PIC clause."""
    records = (ir_data.get("data_model") or {}).get("records") or []
    hv_norm = (host_var_cobol or "").upper().replace(" ", "")
    for rec in records:
        rn = (rec.get("name") or "").upper().replace(" ", "")
        if rn == hv_norm:
            for f in rec.get("fields") or []:
                fn = (f.get("name") or "").upper().replace(" ", "")
                if fn == hv_norm:
                    return f.get("pic")
        # RCA-4: Also search fields when host var may be nested (e.g. 05 SQL-ORDER-ID under 01 WS-SQL)
        for f in rec.get("fields") or []:
            fn = (f.get("name") or "").upper().replace(" ", "")
            if fn == hv_norm:
                return f.get("pic")
    return None


def _extract_where_columns(
    sql_text: str, ir_data: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """RCA #3: Extract column names from WHERE clause (e.g. WHERE CUSTOMER_ID = :SQL-CUSTOMER-ID)."""
    if not sql_text or "WHERE" not in sql_text.upper():
        return []
    cols = []
    where_match = re.search(
        r"\bWHERE\s+(.+?)(?:\s+ORDER\s+|\s+GROUP\s+|\s+FOR\s+|\s*$)",
        sql_text, re.IGNORECASE | re.DOTALL
    )
    if not where_match:
        return []
    where_clause = where_match.group(1)
    for m in RE_WHERE_PAIRS.finditer(where_clause):
        col_name = m.group(1).strip().split(".")[-1]
        host_var = m.group(2).strip()
        if col_name and _normalize_col_name(col_name) and ":" not in col_name:
            pic = _get_host_var_pic(ir_data, host_var) if ir_data else None
            cols.append({
                "name": col_name,
                "type": _pic_to_sql_type(pic) if pic else "VARCHAR(255)",
                "nullable": True,
                "inferred": True,
                "from_where": True,
            })
    return cols


def _extract_columns_from_sql(
    sql_text: str, sql_type: str, ir_data: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """Extract column names from SQL text when possible."""
    if not sql_text:
        return []
    up = sql_text.upper()
    cols: List[Dict[str, Any]] = []

    if sql_type in ("SELECT", "FETCH") and "FROM" in up:
        m = RE_SELECT_COLS.search(sql_text)
        if m:
            col_list = m.group(1).strip()
            if col_list != "*":
                for part in col_list.split(","):
                    part = part.strip()
                    # SELECT col INTO :hv or SELECT col1, col2 - column is before INTO or first token
                    tokens = part.split()
                    if "INTO" in tokens:
                        idx = tokens.index("INTO")
                        name = tokens[0].split(".")[-1] if idx > 0 else ""
                    else:
                        name = tokens[-1].split(".")[-1] if tokens else ""
                    name = _normalize_col_name(name)
                    if name:
                        pic = _get_host_var_pic(ir_data, f"SQL-{name.replace('_', '-')}") if ir_data and name else None
                        cols.append({
                            "name": name,
                            "type": _pic_to_sql_type(pic) if pic else "VARCHAR(255)",
                            "nullable": True,
                            "inferred": True,
                        })

    elif sql_type == "INSERT" and "(" in up:
        m = RE_INSERT_COLS.search(sql_text)
        if m:
            col_names = []
            for part in m.group(1).split(","):
                name = _normalize_col_name(part.strip().split(".")[-1])
                if name:
                    col_names.append(name)
            # RCA-4: Extract host vars from VALUES (:v1, :v2, ...) for PIC-based type inference
            host_vars = []
            vm = RE_INSERT_VALUES.search(sql_text)
            if vm:
                values_part = vm.group(1)
                for match in RE_HOST_VAR.finditer(values_part):
                    host_vars.append(match.group(1))
            for i, name in enumerate(col_names):
                col_type = "VARCHAR(255)"
                if ir_data and i < len(host_vars):
                    pic = _get_host_var_pic(ir_data, host_vars[i])
                    if pic:
                        col_type = _pic_to_sql_type(pic)
                cols.append({"name": name, "type": col_type, "nullable": True, "inferred": True})

    elif sql_type == "UPDATE" and "SET" in up:
        # UPDATE table SET col1 = :v1, col2 = :v2
        set_match = re.search(r"SET\s+(.+?)(?:\s+WHERE\s|$)", sql_text, re.IGNORECASE | re.DOTALL)
        if set_match:
            set_clause = set_match.group(1)
            for part in set_clause.split(","):
                # col = :var or col = value
                eq_parts = part.strip().split("=", 1)
                lhs = eq_parts[0].strip().split(".")[-1]
                rhs = eq_parts[1].strip() if len(eq_parts) > 1 else ""
                name = _normalize_col_name(lhs)
                if name:
                    # RCA-4: Extract host var from RHS for PIC-based type inference
                    col_type = "VARCHAR(255)"
                    if ir_data and rhs.startswith(":"):
                        host_var = rhs.lstrip(":").strip()
                        if host_var:
                            pic = _get_host_var_pic(ir_data, host_var)
                            if pic:
                                col_type = _pic_to_sql_type(pic)
                    cols.append({"name": name, "type": col_type, "nullable": True, "inferred": True})

    return cols


def infer_ddl_from_ir(ir_files: Dict[str, Path]) -> Dict[str, Any]:
    """
    Infer DB2 table definitions from IR sql_statements and dialects.db2.

    Args:
        ir_files: Dict mapping program_name -> path to IR.json

    Returns:
        { "tables": [ { "name": "TABLENAME", "source": "inferred", "columns": [...], "programs": [...] } ] }
    """
    tables_by_name: Dict[str, Dict[str, Any]] = {}
    all_db2_statements: List[Dict[str, Any]] = []

    for program_name, ir_path in (ir_files or {}).items():
        if not ir_path or not Path(ir_path).exists():
            continue
        try:
            with open(ir_path, "r", encoding="utf-8") as f:
                ir_data = json.load(f)
        except Exception as e:
            logger.warning(f"Could not load IR {ir_path}: {e}")
            continue

        metadata = ir_data.get("metadata") or {}
        sql_meta = metadata.get("sql_statements") or {}

        # Skip CICS-only programs
        if sql_meta.get("count", 0) == 0:
            types = sql_meta.get("types") or []
            if all((t or "").upper().startswith("CICS_") for t in types if t):
                continue

        # Tables from metadata.sql_statements.tables
        meta_tables = sql_meta.get("tables") or []
        for tbl in meta_tables:
            tbl = (tbl or "").strip()
            if not tbl:
                continue
            if not is_plausible_db2_table_name(tbl):
                logger.debug(f"Skipping non-plausible inferred table name from metadata: {tbl!r}")
                continue
            if tbl not in tables_by_name:
                tables_by_name[tbl] = {
                    "name": tbl,
                    "source": "inferred",
                    "source_file": None,
                    "columns": [],
                    "programs": [],
                }
            if program_name not in tables_by_name[tbl]["programs"]:
                tables_by_name[tbl]["programs"].append(program_name)

        # Tables and columns from dialects.db2.statements
        db2 = metadata.get("dialects") or {}
        db2 = db2.get("db2") or {}
        statements = db2.get("statements") or []

        for stmt in statements:
            if not isinstance(stmt, dict):
                continue
            stmt_tables = stmt.get("tables") or stmt.get("metadata", {}).get("tables") or []
            stmt_cols = list(stmt.get("columns") or [])
            for c in (stmt.get("metadata", {}).get("columns") or []):
                if isinstance(c, dict) and c.get("name"):
                    stmt_cols.append(c)
                elif isinstance(c, str):
                    tok = c.strip().split()[0].split(".")[-1] if c.strip().split() else ""
                    if _normalize_col_name(tok):
                        stmt_cols.append({"name": _normalize_col_name(tok)})
            sql_type = (stmt.get("sql_type") or stmt.get("type") or "").upper()
            # RCA 1.4: Also check sql_text (IR dialects.db2 uses this key)
            raw_sql = stmt.get("original_sql") or stmt.get("raw_text") or stmt.get("sql_text") or ""

            for tbl in stmt_tables:
                tbl = (tbl or "").strip()
                if not tbl:
                    continue
                if not is_plausible_db2_table_name(tbl):
                    logger.debug(f"Skipping non-plausible inferred table name from statement: {tbl!r}")
                    continue
                if tbl not in tables_by_name:
                    tables_by_name[tbl] = {
                        "name": tbl,
                        "source": "inferred",
                        "source_file": None,
                        "columns": [],
                        "programs": [],
                    }
                if program_name not in tables_by_name[tbl]["programs"]:
                    tables_by_name[tbl]["programs"].append(program_name)

                if stmt_cols:
                    seen = {c.get("name") for c in tables_by_name[tbl]["columns"] if c.get("name")}
                    for c in stmt_cols:
                        cn = c.get("name") if isinstance(c, dict) else str(c)
                        if cn and cn not in seen:
                            seen.add(cn)
                            tables_by_name[tbl]["columns"].append({
                                "name": cn,
                                "type": (c.get("type", "VARCHAR(255)") if isinstance(c, dict) else "VARCHAR(255)"),
                                "nullable": c.get("nullable", True) if isinstance(c, dict) else True,
                                "inferred": True,
                            })
                elif raw_sql:
                    inferred = _extract_columns_from_sql(raw_sql, sql_type, ir_data)
                    if inferred:
                        if not tables_by_name[tbl]["columns"]:
                            tables_by_name[tbl]["columns"] = inferred
                        else:
                            seen = {c.get("name") for c in tables_by_name[tbl]["columns"] if c.get("name")}
                            for col in inferred:
                                if col.get("name") and col["name"] not in seen:
                                    seen.add(col["name"])
                                    tables_by_name[tbl]["columns"].append(col)
                # RCA #3: Always add WHERE clause columns when raw_sql exists (e.g. CUSTOMER_ID)
                if raw_sql:
                    where_cols = _extract_where_columns(raw_sql, ir_data)
                    if where_cols:
                        seen = {c.get("name") for c in tables_by_name[tbl]["columns"] if c.get("name")}
                        for col in where_cols:
                            if col.get("name") and col["name"] not in seen:
                                seen.add(col["name"])
                                tables_by_name[tbl]["columns"].append(col)

            all_db2_statements.extend(statements)

    # RCA 1.4: Fallback - for tables with no columns, scan all db2 statements for SQL mentioning this table
    if all_db2_statements:
        for tbl_name in list(tables_by_name.keys()):
            if tables_by_name[tbl_name]["columns"]:
                continue
            for stmt in all_db2_statements:
                if not isinstance(stmt, dict):
                    continue
                raw_sql = stmt.get("original_sql") or stmt.get("raw_text") or stmt.get("sql_text") or ""
                if not raw_sql or tbl_name.upper() not in raw_sql.upper():
                    continue
                sql_type = (stmt.get("sql_type") or stmt.get("type") or "").upper()
                inferred = _extract_columns_from_sql(raw_sql, sql_type)
                if inferred:
                    tables_by_name[tbl_name]["columns"] = inferred
                    break

    result_tables = []
    for t in sorted(tables_by_name.keys()):
        entry = tables_by_name[t]
        if entry.get("columns"):
            result_tables.append(entry)
        else:
            result_tables.append({
                "name": entry["name"],
                "source": "inferred",
                "source_file": None,
                "columns": [],
                "programs": entry.get("programs", []),
            })

    return {"tables": result_tables}


def infer_and_write_ddl(
    ir_files: Dict[str, Path],
    output_path: Path,
) -> Dict[str, Any]:
    """
    Infer DDL from IR and write to output_path.
    Returns { "success": bool, "path": str, "data": dict, "error": optional str }
    """
    if not ir_files:
        return {"success": False, "path": str(output_path), "data": {"tables": []}, "error": "No IR files"}

    data = infer_ddl_from_ir(ir_files)
    if not data.get("tables"):
        logger.info("DB2 DDL inference: no tables found in IR")
        return {"success": True, "path": str(output_path), "data": data}

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        logger.info(f"DB2 DDL inference: wrote {len(data['tables'])} inferred table(s) to {output_path}")
        return {"success": True, "path": str(output_path), "data": data}
    except Exception as e:
        logger.error(f"Failed to write inferred db2_ddl.json: {e}", exc_info=True)
        return {"success": False, "path": str(output_path), "data": data, "error": str(e)}
