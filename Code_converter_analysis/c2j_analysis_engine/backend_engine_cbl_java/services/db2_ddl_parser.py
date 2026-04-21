"""
DB2 DDL Parser

Lightweight parser for DB2 DDL files (.sql).
Extracts CREATE TABLE name and column list (name, type, nullability).
"""
from pathlib import Path
import json
import re
from typing import Dict, Any, List
from utils.system_logging import SystemLogger

logger = SystemLogger("services.db2_ddl_parser")

# CREATE TABLE name ( ... ); we match table name and then capture until matching parens
RE_CREATE_TABLE = re.compile(r"CREATE\s+TABLE\s+(\w+)\s*\(", re.IGNORECASE)


def _extract_columns_from_body(body: str) -> List[Dict[str, Any]]:
    """Parse column definitions from the ( ... ) body. One line per column typical."""
    columns: List[Dict[str, Any]] = []
    for line in body.splitlines():
        line = line.strip().rstrip(",").strip()
        if not line:
            continue
        u = line.upper()
        if u.startswith("PRIMARY") or u.startswith("FOREIGN") or u.startswith("UNIQUE") or u.startswith("CHECK") or u.startswith("IN "):
            continue
        # Column: first word = name, rest = type and modifiers
        m = re.match(r"^(\w+)\s+(.+)$", line)
        if not m:
            continue
        col_name = m.group(1)
        rest = m.group(2).strip()
        # Type is everything up to NOT NULL / NULL / WITH DEFAULT (or end)
        col_type = rest
        for sep in ("NOT NULL", "NULL ", "WITH DEFAULT"):
            idx = rest.upper().find(sep)
            if idx >= 0:
                col_type = rest[:idx].strip().rstrip(",")
                break
        nullable = "NOT NULL" not in rest.upper()
        columns.append({"name": col_name, "type": col_type, "nullable": nullable})
    return columns


def _parse_sql_file(sql_path: Path) -> List[Dict[str, Any]]:
    """Parse a single SQL file for CREATE TABLE statements. Returns list of table defs."""
    try:
        text = sql_path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        logger.warning(f"Could not read SQL file {sql_path}: {e}")
        return []

    tables: List[Dict[str, Any]] = []
    for m in RE_CREATE_TABLE.finditer(text):
        table_name = m.group(1)
        start = m.end()
        depth = 1
        i = start
        while i < len(text) and depth > 0:
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
            i += 1
        body = text[start:i - 1] if depth == 0 else text[start:start + 2000]
        columns = _extract_columns_from_body(body)
        tables.append({
            "name": table_name,
            "source_file": sql_path.name,
            "columns": columns,
        })
    return tables


def parse_ddl_files(ddl_paths: List[Path], output_path: Path) -> Dict[str, Any]:
    """
    Parse all DDL files and write db2_ddl.json.
    Returns { "success": bool, "path": str, "data": dict, "error": optional str }
    """
    all_tables: List[Dict[str, Any]] = []
    for p in ddl_paths:
        try:
            tables = _parse_sql_file(p)
            all_tables.extend(tables)
        except Exception as e:
            logger.warning(f"DDL parse error for {p}: {e}")

    payload = {"tables": all_tables}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        return {"success": True, "path": str(output_path), "data": payload}
    except Exception as e:
        logger.error(f"Failed to write db2_ddl.json: {e}", exc_info=True)
        return {"success": False, "path": str(output_path), "data": payload, "error": str(e)}
