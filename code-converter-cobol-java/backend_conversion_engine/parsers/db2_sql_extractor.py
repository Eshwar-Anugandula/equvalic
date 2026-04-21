"""
DB2 Embedded SQL Extractor

Primary:  In-process SQLGlot (pip) — AST-based SQL parsing when ``sqlglot`` is installed
Fallback: Regex-based extraction — used when SQLGlot is missing or parse fails

Extracts EXEC SQL ... END-EXEC blocks from COBOL source, classifies
statement types, extracts host variables, tables, columns, joins,
and cursor definitions.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

try:
    from sqlglot import exp, parse_one

    _SQLGLOT_AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    _SQLGLOT_AVAILABLE = False
    exp = None  # type: ignore[misc, assignment]
    parse_one = None  # type: ignore[misc, assignment]


@dataclass
class SqlBlock:
    """A single EXEC SQL ... END-EXEC block extracted from COBOL source."""
    sql_text: str
    statement_type: str
    line_number: int = 0
    paragraph_name: Optional[str] = None
    host_variables: List[Dict[str, Any]] = field(default_factory=list)
    cursor_name: Optional[str] = None
    table_names: List[str] = field(default_factory=list)
    includes: List[str] = field(default_factory=list)
    whenever_action: Optional[str] = None
    columns: List[Dict[str, Any]] = field(default_factory=list)
    joins: List[Dict[str, Any]] = field(default_factory=list)
    where_clause: Optional[str] = None
    aggregations: List[str] = field(default_factory=list)
    subqueries: List[Dict[str, Any]] = field(default_factory=list)
    cursor_info: Optional[Dict[str, Any]] = None
    parsed_by: str = "regex"


_HOST_VAR_IN_SQL = re.compile(r":([A-Za-z][A-Za-z0-9_-]*)")


class Db2SqlExtractor:
    """Extracts and classifies EXEC SQL blocks from COBOL source code."""

    _EXEC_SQL_RE = re.compile(r"EXEC\s+SQL\s+(.*?)\s*END-EXEC", re.IGNORECASE | re.DOTALL)
    _HOST_VAR_RE = re.compile(r":([A-Za-z][A-Za-z0-9_-]*)(?::([A-Za-z][A-Za-z0-9_-]*))?")
    _PARAGRAPH_RE = re.compile(r"^\s{1,7}([A-Za-z0-9][\w-]*)\s*\.\s*$", re.MULTILINE)
    _TABLE_RE = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+([A-Za-z][A-Za-z0-9_.]*)", re.IGNORECASE)

    def __init__(self, use_sqlglot: bool = True):
        self.use_sqlglot = use_sqlglot and _SQLGLOT_AVAILABLE

    @staticmethod
    def sqlglot_available() -> bool:
        return _SQLGLOT_AVAILABLE

    def extract_sql_blocks(self, cobol_source: str) -> List[SqlBlock]:
        raw_blocks = self._extract_raw_blocks(cobol_source)
        if not raw_blocks:
            return []
        if not self.use_sqlglot:
            logger.info(
                "[DB2] Regex extracted %d SQL blocks (SQLGlot disabled or not installed)",
                len(raw_blocks),
            )
            return raw_blocks
        try:
            n_enriched = self._enrich_via_sqlglot(raw_blocks)
            if n_enriched > 0:
                logger.info(
                    "[DB2] SQLGlot enriched %d/%d SQL blocks",
                    n_enriched,
                    len(raw_blocks),
                )
            else:
                logger.debug(
                    "[DB2] SQLGlot did not enrich any blocks — keeping regex extraction"
                )
            return raw_blocks
        except Exception as e:
            logger.warning(
                "[DB2] SQLGlot enrichment failed: %s — using regex-only data",
                e,
            )
            logger.info("[DB2] Regex extracted %d SQL blocks", len(raw_blocks))
            return raw_blocks

    def _extract_raw_blocks(self, cobol_source: str) -> List[SqlBlock]:
        blocks: List[SqlBlock] = []
        lines = cobol_source.split("\n")
        paragraph_at_line = self._build_paragraph_map(lines)
        for match in self._EXEC_SQL_RE.finditer(cobol_source):
            raw_sql = self._clean_sql(match.group(1))
            line_no = cobol_source[: match.start()].count("\n") + 1
            para = self._find_paragraph(paragraph_at_line, line_no)
            stmt_type = self._classify(raw_sql)
            blocks.append(
                SqlBlock(
                    sql_text=raw_sql,
                    statement_type=stmt_type,
                    line_number=line_no,
                    paragraph_name=para,
                    host_variables=self._extract_host_variables(raw_sql),
                    cursor_name=self._extract_cursor_name(raw_sql, stmt_type),
                    table_names=self._extract_tables(raw_sql),
                    includes=self._extract_includes(raw_sql, stmt_type),
                    whenever_action=self._extract_whenever(raw_sql, stmt_type),
                    parsed_by="regex",
                )
            )
        return blocks

    def _neutralize_host_vars(self, sql: str) -> str:
        """Replace :HOST-VAR placeholders so SQLGlot can parse DB2 embedded SQL."""

        def repl(m: re.Match) -> str:
            return f"__HV_{m.group(1).replace('-', '_')}__"

        return _HOST_VAR_IN_SQL.sub(repl, sql)

    def _try_parse_sql(self, sql: str) -> Tuple[Optional[Any], Optional[str]]:
        """Return (expression, dialect_name) or (None, None)."""
        if not parse_one or not exp:
            return None, None
        variants = (sql, self._neutralize_host_vars(sql))
        dialects = ("db2", "postgres", "ansi", None)
        for text in variants:
            if not text.strip():
                continue
            for dialect in dialects:
                try:
                    root = parse_one(text, dialect=dialect)
                    if root:
                        return root, dialect or "ansi"
                except Exception:
                    continue
        return None, None

    def _collect_tables(self, root: Any) -> List[str]:
        names: List[str] = []
        seen: set = set()
        for table in root.find_all(exp.Table):
            n = table.name
            if not n:
                continue
            base = str(n).split(".")[-1].strip('"').upper()
            if base.startswith("__HV_"):
                continue
            if base and base not in seen:
                seen.add(base)
                names.append(base)
        return names

    def _collect_columns(self, root: Any) -> List[Dict[str, Any]]:
        cols: List[Dict[str, Any]] = []
        seen: set = set()
        for col in root.find_all(exp.Column):
            cname = (col.name or "").strip('"') if col.name else ""
            tname = ""
            if col.table:
                tname = str(col.table).strip('"').upper()
            key = (tname, cname.upper())
            if not cname or key in seen or cname.upper().startswith("__HV_"):
                continue
            seen.add(key)
            entry: Dict[str, Any] = {"name": cname}
            if tname:
                entry["table"] = tname
            cols.append(entry)
        return cols

    def _collect_where_clause(self, root: Any, dialect: Optional[str]) -> Optional[str]:
        w = root.find(exp.Where)
        if not w:
            return None
        try:
            return w.this.sql(dialect=dialect or "ansi")
        except Exception:
            try:
                return w.this.sql()
            except Exception:
                return None

    def _collect_joins(self, root: Any, dialect: Optional[str]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for join in root.find_all(exp.Join):
            try:
                sql_txt = join.sql(dialect=dialect or "ansi")
            except Exception:
                sql_txt = join.sql()
            out.append({"sql": sql_txt})
        return out

    def _collect_aggregations(self, root: Any) -> List[str]:
        names: List[str] = []
        for node in root.find_all(exp.AggFunc):
            try:
                names.append(node.sql())
            except Exception:
                names.append(node.__class__.__name__)
        return names

    def _collect_subqueries(self, root: Any, dialect: Optional[str]) -> List[Dict[str, Any]]:
        subs: List[Dict[str, Any]] = []
        for sq in root.find_all(exp.Subquery):
            try:
                sql_txt = sq.sql(dialect=dialect or "ansi")
            except Exception:
                sql_txt = sq.sql()
            subs.append({"sql": sql_txt})
        return subs

    def _enrich_single_block(self, block: SqlBlock) -> bool:
        sql = block.sql_text
        if not sql or not sql.strip():
            return False
        if block.statement_type in ("INCLUDE", "WHENEVER"):
            return False

        root, dialect = self._try_parse_sql(sql)
        if root is None:
            return False

        tables = self._collect_tables(root)
        if tables:
            block.table_names = tables

        block.columns = self._collect_columns(root)
        block.joins = self._collect_joins(root, dialect)
        block.where_clause = self._collect_where_clause(root, dialect)
        block.aggregations = self._collect_aggregations(root)
        block.subqueries = self._collect_subqueries(root, dialect)

        if block.statement_type == "DECLARE_CURSOR" and block.cursor_name:
            sel = root.find(exp.Select)
            if sel:
                try:
                    block.cursor_info = {
                        "cursor_name": block.cursor_name,
                        "select_sql": sel.sql(dialect=dialect or "ansi"),
                    }
                except Exception:
                    block.cursor_info = {"cursor_name": block.cursor_name}

        block.parsed_by = "sqlglot"
        return True

    def _enrich_via_sqlglot(self, blocks: List[SqlBlock]) -> int:
        """Enrich blocks in place. Returns count of blocks successfully parsed."""
        n = 0
        for block in blocks:
            try:
                if self._enrich_single_block(block):
                    n += 1
            except Exception as ex:
                logger.debug(
                    "[DB2] SQLGlot skipped block at line %s: %s",
                    block.line_number,
                    ex,
                )
        return n

    def _classify(self, sql: str) -> str:
        upper = sql.strip().upper()
        for kw, st in [
            ("DECLARE", "DECLARE_CURSOR"),
            ("OPEN", "OPEN_CURSOR"),
            ("FETCH", "FETCH"),
            ("CLOSE", "CLOSE_CURSOR"),
            ("SELECT", "SELECT"),
            ("INSERT", "INSERT"),
            ("UPDATE", "UPDATE"),
            ("DELETE", "DELETE"),
            ("COMMIT", "COMMIT"),
            ("ROLLBACK", "ROLLBACK"),
            ("INCLUDE", "INCLUDE"),
            ("WHENEVER", "WHENEVER"),
        ]:
            if upper.startswith(kw):
                if kw == "DECLARE" and "CURSOR" not in upper:
                    continue
                return st
        return "OTHER"

    def _extract_host_variables(self, sql: str) -> List[Dict[str, Any]]:
        variables, seen = [], set()
        for m in self._HOST_VAR_RE.finditer(sql):
            var_name = m.group(1).upper()
            indicator = m.group(2).upper() if m.group(2) else None
            key = (var_name, indicator)
            if key not in seen:
                seen.add(key)
                variables.append(
                    {
                        "name": var_name,
                        "indicator": indicator,
                        "nullable": indicator is not None,
                    }
                )
        return variables

    def _extract_tables(self, sql: str) -> List[str]:
        tables, seen = [], set()
        for m in self._TABLE_RE.finditer(sql):
            tbl = m.group(1).upper()
            if tbl not in seen and tbl not in ("SQLCA", "SQLDA"):
                seen.add(tbl)
                tables.append(tbl)
        return tables

    def _extract_cursor_name(self, sql: str, stmt_type: str) -> Optional[str]:
        if stmt_type == "DECLARE_CURSOR":
            m = re.match(r"DECLARE\s+(\S+)\s+CURSOR", sql, re.IGNORECASE)
            return m.group(1).upper() if m else None
        if stmt_type in ("OPEN_CURSOR", "CLOSE_CURSOR"):
            parts = sql.strip().split()
            return parts[1].upper() if len(parts) > 1 else None
        if stmt_type == "FETCH":
            m = re.match(r"FETCH\s+(\S+)", sql, re.IGNORECASE)
            return m.group(1).upper() if m else None
        return None

    def _extract_includes(self, sql: str, stmt_type: str) -> List[str]:
        if stmt_type != "INCLUDE":
            return []
        parts = sql.strip().split()
        return [parts[1].upper()] if len(parts) > 1 else []

    def _extract_whenever(self, sql: str, stmt_type: str) -> Optional[str]:
        return sql.strip() if stmt_type == "WHENEVER" else None

    def _clean_sql(self, raw: str) -> str:
        cleaned = re.sub(r"\n\s{6}-", " ", raw)
        return re.sub(r"\s+", " ", cleaned).strip()

    def _build_paragraph_map(self, lines: List[str]) -> Dict[int, str]:
        para_map: Dict[int, str] = {}
        current_para = None
        for i, line in enumerate(lines, 1):
            m = self._PARAGRAPH_RE.match(line)
            if m:
                current_para = m.group(1)
            if current_para:
                para_map[i] = current_para
        return para_map

    def _find_paragraph(self, para_map: Dict[int, str], line_no: int) -> Optional[str]:
        return para_map.get(line_no)
