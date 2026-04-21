"""
SQL Analyzer - Extracts entities and DTOs from SQL statements
Dynamically analyzes SQL metadata to generate required classes
"""

import logging
from pathlib import Path
import importlib.util as _ilu
import re
from typing import Optional

from generators.complexity_inventory import PatternEvent
from utils.naming_utils import NamingUtils
from utils.type_mapper import TypeMapper

logger = logging.getLogger(__name__)


def _load_is_plausible_db2_table_name():
    try:
        from shared.sql_table_inference import is_plausible_db2_table_name as fn

        return fn
    except ImportError:
        pass
    ws = Path(__file__).resolve().parents[3] / "shared" / "sql_table_inference.py"
    if ws.is_file():
        spec = _ilu.spec_from_file_location("_ws_sql_table_inference_ce", ws)
        mod = _ilu.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        return getattr(mod, "is_plausible_db2_table_name")

    def _fallback(name: str) -> bool:
        n = (name or "").strip()
        return len(n) >= 2 and n.upper() not in {"OF", "AS", "ON", "OR", "AND", "IS", "IN"}

    return _fallback


is_plausible_db2_table_name = _load_is_plausible_db2_table_name()


class SQLAnalyzer:
    """Analyzes SQL statements to extract entity and DTO requirements"""

    # ── Pattern detectors for complexity inventory (R9.1) ────────────
    _PATTERN_DETECTORS = [
        ('cte', re.compile(r'\bWITH\s+\w+\s+AS\s*\(', re.IGNORECASE), 'no_support'),
        ('merge', re.compile(r'^\s*MERGE\s+', re.IGNORECASE | re.MULTILINE), 'no_support'),
        ('fetch_first', re.compile(r'\bFETCH\s+FIRST\s+', re.IGNORECASE), 'partial_support'),
        ('where_current_of', re.compile(r'\bWHERE\s+CURRENT\s+OF\b', re.IGNORECASE), 'no_support'),
        ('indicator_var', re.compile(r':\w[\w-]*\s+:\w[\w-]*', re.IGNORECASE), 'partial_support'),
    ]

    _DB2_FUNCTIONS = ['VALUE(', 'DAYS(', 'TIMESTAMP_FORMAT(']

    _SUBQUERY_RE = re.compile(r'\(\s*SELECT\s+', re.IGNORECASE)

    _DECIMAL_MULTIARG_RE = re.compile(r'\bDECIMAL\s*\(\s*[^,)]+\s*,', re.IGNORECASE)

    def __init__(self):
        self.naming = NamingUtils()
        self.type_mapper = TypeMapper()
        self._last_into_host_vars: list = []
        self.complexity_inventory = None  # Set by ServiceGenerator; None = no-op
        self._composite_pk_recorded: set = set()

    def _resolve_table_to_entity(
        self, table_name: str, entity_catalog: list
    ) -> Optional[dict]:
        """Deterministic table-name-to-entity-definition resolution.

        Match order (case-insensitive):
          1. entity_def['table_name']
          2. entity_def['mapped_from']
          3. entity_def['cobol_record_name']

        Returns the first matching entity_def dict, or None with a WARNING
        log if no match is found (R1a.5 / R6.3 skip behavior).
        """
        if not table_name or not entity_catalog:
            if table_name:
                logger.warning(
                    "Cannot resolve table '%s': entity catalog is empty.",
                    table_name,
                )
            return None

        target = table_name.strip().upper()

        # Pass 1 — match on table_name
        for entity_def in entity_catalog:
            candidate = (entity_def.get("table_name") or "").strip().upper()
            if candidate and candidate == target:
                return entity_def

        # Pass 2 — match on mapped_from
        for entity_def in entity_catalog:
            candidate = (entity_def.get("mapped_from") or "").strip().upper()
            if candidate and candidate == target:
                return entity_def

        # Pass 3 — match on cobol_record_name
        for entity_def in entity_catalog:
            candidate = (
                entity_def.get("cobol_record_name") or ""
            ).strip().upper()
            if candidate and candidate == target:
                return entity_def

        logger.warning(
            "No entity definition found for table '%s'; skipping method "
            "derivation for this table.",
            table_name,
        )
        return None

    # ── INTO-clause detection regex ──────────────────────────────────
    _INTO_DETECT_RE = re.compile(
        r'\bINTO\s+:[A-Za-z][\w-]*', re.IGNORECASE
    )

    def _has_into_clause(self, parsed_sql: dict, original_sql: str) -> bool:
        """Return True when the SQL statement contains a SELECT … INTO :host-var.

        Checks parsed_sql['has_into'] first (set by sqlglot enricher when
        available), then falls back to a regex scan of the original SQL text.
        """
        if parsed_sql.get('has_into'):
            return True
        if original_sql and self._INTO_DETECT_RE.search(original_sql):
            return True
        return False

    # ── Regex fallback for WHERE-column extraction ───────────────────
    _WHERE_COL_RE = re.compile(
        r'(?:^|AND|OR)\s+'           # start of clause or boolean connector
        r'(?:[\w]+\.)?\s*'           # optional table alias (e.g. "t.")
        r'(\w+)'                     # ← column name (capture group 1)
        r'\s*(?:[=<>!]+|'            # comparison operators
        r'\bIN\b|\bBETWEEN\b|'       # IN / BETWEEN
        r'\bLIKE\b|'                 # LIKE
        r'\bIS\b)',                   # IS [NOT] NULL
        re.IGNORECASE,
    )

    def _extract_where_columns_regex(self, original_sql: str) -> list:
        """Extract column names from the WHERE clause using regex.

        This is the fallback path used when sqlglot-enriched
        ``parsed_sql['where_columns']`` is absent.  It returns raw
        DB-column names (UPPER-CASE) suitable for set comparison against
        ``entity_def['primary_key_columns']``.
        """
        if not original_sql:
            return []

        sql_upper = original_sql.upper()
        where_idx = sql_upper.find('WHERE')
        if where_idx == -1:
            return []

        where_clause = original_sql[where_idx + 5:]

        # Trim at the first trailing keyword
        for kw in ('ORDER BY', 'GROUP BY', 'HAVING', 'UNION',
                    'EXCEPT', 'INTERSECT', 'FOR UPDATE', 'FETCH FIRST'):
            kw_idx = where_clause.upper().find(kw)
            if kw_idx != -1:
                where_clause = where_clause[:kw_idx]

        _SQL_KEYWORDS = {
            'AND', 'OR', 'NOT', 'NULL', 'TRUE', 'FALSE',
            'CURRENT', 'DATE', 'TIME', 'TIMESTAMP', 'SELECT',
            'FROM', 'WHERE', 'IS', 'IN', 'BETWEEN', 'LIKE',
            'EXISTS', 'CASE', 'WHEN', 'THEN', 'ELSE', 'END',
        }

        columns: list[str] = []
        for match in self._WHERE_COL_RE.finditer(where_clause):
            col = match.group(1).strip().upper()
            if col and col not in _SQL_KEYWORDS and not col.startswith(':'):
                columns.append(col)

        # Also pick up the very first column (before any AND/OR)
        first_match = re.match(
            r'\s*(?:[\w]+\.)?\s*(\w+)\s*(?:[=<>!]+|\bIN\b|\bBETWEEN\b|\bLIKE\b|\bIS\b)',
            where_clause,
            re.IGNORECASE,
        )
        if first_match:
            col = first_match.group(1).strip().upper()
            if col and col not in _SQL_KEYWORDS and not col.startswith(':') and col not in columns:
                columns.insert(0, col)

        return columns

    def _is_single_row_query(
        self, parsed_sql: dict, original_sql: str,
        entity_def: dict,
    ) -> bool:
        """Determine if a SELECT returns at most one row.

        Rules (v1.3, set-superset):
          1. IF _has_into_clause(parsed_sql, original_sql) → True
          2. ELSE IF normalized_where_columns ⊇ primary_key_columns → True
          3. ELSE → False

        Raises:
            ValueError: when *entity_def* is None or missing
                ``primary_key_fields`` (R1a.4).

        Comparison:
            WHERE columns come from parsed_sql['where_columns'] (sqlglot) or
            regex fallback.  They are in DB-column form (SNAKE_CASE).
            Compare against entity_def['primary_key_columns'] (same form).
            Normalization: UPPER() both sides, compare as sets.
        """
        if entity_def is None or 'primary_key_fields' not in entity_def:
            raise ValueError(
                "_is_single_row_query requires entity_def with primary_key_fields"
            )

        # Rule 1 — SELECT … INTO :host-var → single row
        if self._has_into_clause(parsed_sql, original_sql):
            return True

        # Build PK column set (UPPER-normalized)
        pk_cols = {c.upper() for c in entity_def.get('primary_key_columns', [])}
        if not pk_cols:
            return False  # No PK detected → multi-row by default

        # Build WHERE column set (UPPER-normalized)
        where_cols = {
            c.upper()
            for c in parsed_sql.get('where_columns', [])
        }
        if not where_cols:
            where_cols = {
                c.upper()
                for c in self._extract_where_columns_regex(original_sql)
            }

        # Rule 2 — WHERE columns ⊇ PK columns → single row
        return pk_cols.issubset(where_cols)

    def _classify_update(
        self, parsed_sql: dict, original_sql: str, entity_def: dict,
    ) -> str:
        """Classify an UPDATE statement as 'targeted' or 'bulk'.

        Rule: targeted if WHERE columns are a superset of the entity's
        PK columns.  Same set-superset logic as _is_single_row_query (R1.10).

        Returns:
            'targeted' — fetch-mutate-save is semantically safe, O(1) rows
            'bulk'     — fetch-mutate-save works but is O(N); telemeter
        """
        if entity_def is None or not entity_def.get('primary_key_columns'):
            return 'bulk'  # No PK → can't be targeted

        pk_cols = {c.upper() for c in entity_def['primary_key_columns']}
        where_cols = {
            c.upper()
            for c in parsed_sql.get('where_columns', [])
        } or {
            c.upper()
            for c in self._extract_where_columns_regex(original_sql)
        }

        return 'targeted' if pk_cols.issubset(where_cols) and where_cols else 'bulk'

    # ── Pattern detection for complexity inventory (R9.1) ────────────

    def _has_subquery(self, parsed_sql: dict, sql_text: str) -> bool:
        """Detect subqueries — prefer sqlglot metadata, fall back to regex."""
        if parsed_sql.get('has_subquery'):
            return True
        return bool(self._SUBQUERY_RE.search(sql_text)) if sql_text else False

    def _detect_patterns(
        self, sql_text: str, sql_type: str, parsed_sql: dict,
        program: str, paragraph: str, line: int,
        entity: str, table: str,
    ) -> None:
        """Run all pattern detectors and record events on self.complexity_inventory.

        No-op when complexity_inventory is None (telemetry is optional).
        """
        if self.complexity_inventory is None:
            return

        # 1. Regex-based simple patterns
        for pattern_name, regex, severity in self._PATTERN_DETECTORS:
            if regex.search(sql_text):
                self.complexity_inventory.record(PatternEvent(
                    pattern=pattern_name, program=program, paragraph=paragraph,
                    line=line, entity=entity, table=table,
                    sql_text=sql_text[:500],
                    context={},
                    severity=severity,
                ))

        # 2. Subquery detection (prefer sqlglot, fall back to regex)
        if self._has_subquery(parsed_sql, sql_text):
            self.complexity_inventory.record(PatternEvent(
                pattern='subquery', program=program, paragraph=paragraph,
                line=line, entity=entity, table=table,
                sql_text=sql_text[:500],
                context={
                    'detected_by': 'sqlglot' if parsed_sql.get('has_subquery') else 'regex',
                },
                severity='partial_support',
            ))

        # 3. DB2 function detection
        sql_upper = sql_text.upper() if sql_text else ''
        for func in self._DB2_FUNCTIONS:
            if func in sql_upper:
                self.complexity_inventory.record(PatternEvent(
                    pattern='db2_function', program=program, paragraph=paragraph,
                    line=line, entity=entity, table=table,
                    sql_text=sql_text[:500],
                    context={'function': func.rstrip('(')},
                    severity='partial_support',
                ))

        # 4. DECIMAL with multi-arg form (e.g. DECIMAL(x, y, z))
        if self._DECIMAL_MULTIARG_RE.search(sql_text):
            self.complexity_inventory.record(PatternEvent(
                pattern='db2_function', program=program, paragraph=paragraph,
                line=line, entity=entity, table=table,
                sql_text=sql_text[:500],
                context={'function': 'DECIMAL_multiarg'},
                severity='partial_support',
            ))

    def _maybe_record_composite_pk(self, entity_def: dict, program: str) -> None:
        """Record composite_pk event once per entity per program."""
        if self.complexity_inventory is None:
            return

        pk_fields = entity_def.get('primary_key_fields') or []
        if len(pk_fields) >= 2:
            key = (program, entity_def.get('name') or entity_def.get('class_name', ''))
            if key not in self._composite_pk_recorded:
                self.complexity_inventory.record(PatternEvent(
                    pattern='composite_pk', program=program, paragraph=None,
                    line=None,
                    entity=entity_def.get('name') or entity_def.get('class_name'),
                    table=entity_def.get('table_name'),
                    sql_text='',
                    context={'pk_fields': pk_fields},
                    severity='partial_support',
                ))
                self._composite_pk_recorded.add(key)

    @staticmethod
    def _sanitize_db_column_name(raw) -> str:
        """Strip COBOL embedded-SQL tails (INTO :HV) from a column label."""
        if raw is None:
            return ""
        s = str(raw).strip()
        if not s:
            return ""
        upper = s.upper()
        idx = upper.find(" INTO ")
        if idx != -1:
            s = s[:idx].strip()
            upper = s.upper()
        # First identifier token if fragments remain (e.g. "COL :HV")
        if " " in s:
            first = s.split()[0].strip()
            if first and not first.startswith(":"):
                s = first
        s = s.strip()
        if s.startswith(":"):
            return ""
        return s

    def _dedupe_entity_columns(self, entity: dict) -> None:
        """Remove duplicate columns after sanitizing names (IR noise vs DDL)."""
        cols = entity.get("columns") or []
        if not cols:
            return
        merged: dict = {}
        order: list = []
        for col in cols:
            raw = col.get("name") or ""
            clean = self._sanitize_db_column_name(raw)
            if not clean:
                continue
            key = clean.upper()
            entry = {**col, "name": key, "java_name": self.naming.to_camel_case(key)}
            if key not in merged:
                merged[key] = entry
                order.append(key)
            else:
                prev = merged[key]
                if prev.get("type") == "String" and entry.get("type") != "String":
                    merged[key] = entry
        entity["columns"] = [merged[k] for k in order]

    # ── DB2 DDL type -> Java type mapping ──

    _DB2_TYPE_MAP = {
        'INTEGER': 'Integer',
        'INT': 'Integer',
        'SMALLINT': 'Short',
        'BIGINT': 'Long',
        'FLOAT': 'Double',
        'DOUBLE': 'Double',
        'REAL': 'Float',
        'DECIMAL': 'java.math.BigDecimal',
        'NUMERIC': 'java.math.BigDecimal',
        'DEC': 'java.math.BigDecimal',
        'CHAR': 'String',
        'CHARACTER': 'String',
        'VARCHAR': 'String',
        'CLOB': 'String',
        'BLOB': 'byte[]',
        'DATE': 'java.time.LocalDate',
        'TIME': 'java.time.LocalTime',
        'TIMESTAMP': 'java.time.LocalDateTime',
    }

    @staticmethod
    def _db2_type_to_java(db2_type: str) -> str:
        """Map a DB2 DDL column type (e.g. 'DECIMAL(15,2)', 'VARCHAR(50)') to a Java type."""
        if not db2_type:
            return 'String'
        # Strip length/precision specifiers: 'DECIMAL(15,2)' -> 'DECIMAL'
        base = db2_type.strip().split('(')[0].upper()
        return SQLAnalyzer._DB2_TYPE_MAP.get(base, 'String')

    def enrich_entities_from_ddl(self, entities: list, db2_ddl: dict) -> list:
        """Enrich IR-extracted entities with authoritative types/nullability from db2_ddl.json.

        For each entity whose table_name matches a DDL table:
          1. Override column types with DDL-authoritative types
          2. Set correct nullability from DDL
          3. Add columns present in DDL but missing from IR extraction

        Args:
            entities: list of entity dicts from extract_entities_from_ir()
            db2_ddl: parsed db2_ddl.json ({"tables": [...]})

        Returns:
            The same list, mutated in-place (also returned for convenience).
        """
        if not db2_ddl:
            for entity in entities:
                self._dedupe_entity_columns(entity)
            return entities
        tables = db2_ddl.get('tables') or []
        if not tables:
            for entity in entities:
                self._dedupe_entity_columns(entity)
            return entities

        # Build lookup: TABLE_NAME (upper) -> list of DDL columns
        ddl_lookup = {}
        for tbl in tables:
            tbl_name = (tbl.get('name') or '').strip().upper()
            raw_name = (tbl.get('name') or '').strip()
            if tbl_name and is_plausible_db2_table_name(raw_name):
                ddl_lookup[tbl_name] = tbl.get('columns') or []

        # Build entity lookup for adding DDL-only tables
        entity_tables = {e['table_name'].upper(): e for e in entities}

        for entity in entities:
            tbl_upper = entity['table_name'].upper()
            ddl_cols = ddl_lookup.get(tbl_upper)
            if not ddl_cols:
                continue

            # Build DDL column lookup: COL_NAME (upper) -> ddl col dict
            ddl_col_map = {}
            for dc in ddl_cols:
                col_name = (dc.get('name') or '').strip().upper()
                if col_name:
                    ddl_col_map[col_name] = dc

            # Enrich existing columns
            existing_col_names = set()
            for col in entity.get('columns', []):
                sn = self._sanitize_db_column_name(col.get("name", ""))
                if sn:
                    col["name"] = sn.upper()
                    col["java_name"] = self.naming.to_camel_case(sn.upper())
                col_upper = col["name"].upper()
                existing_col_names.add(col_upper)
                ddl_col = ddl_col_map.get(col_upper)
                if ddl_col:
                    col['type'] = self._db2_type_to_java(ddl_col.get('type', ''))
                    col['nullable'] = ddl_col.get('nullable', True)

            # Add columns present in DDL but missing from IR extraction
            for dc in ddl_cols:
                col_name = (dc.get('name') or '').strip()
                if col_name.upper() not in existing_col_names:
                    entity['columns'].append({
                        'name': col_name,
                        'java_name': self.naming.to_camel_case(col_name),
                        'type': self._db2_type_to_java(dc.get('type', '')),
                        'nullable': dc.get('nullable', True),
                    })

        # Add DDL tables that have no IR-extracted entity at all
        for tbl_name_upper, ddl_cols in ddl_lookup.items():
            if not is_plausible_db2_table_name(tbl_name_upper):
                continue
            if tbl_name_upper not in entity_tables:
                # Find original-case name from DDL
                original_name = tbl_name_upper
                for tbl in tables:
                    if (tbl.get('name') or '').strip().upper() == tbl_name_upper:
                        original_name = tbl['name'].strip()
                        break
                columns = []
                for dc in ddl_cols:
                    col_name = (dc.get('name') or '').strip()
                    if col_name:
                        columns.append({
                            'name': col_name,
                            'java_name': self.naming.to_camel_case(col_name),
                            'type': self._db2_type_to_java(dc.get('type', '')),
                            'nullable': dc.get('nullable', True),
                        })
                if columns:
                    new_entity = {
                        'table_name': original_name,
                        'class_name': self.naming.to_pascal_case(original_name),
                        'columns': columns,
                    }
                    entities.append(new_entity)
                    entity_tables[tbl_name_upper] = new_entity

        for entity in entities:
            self._dedupe_entity_columns(entity)

        return entities

    
    def extract_entities_from_ir(self, ir_data: dict) -> list:
        """
        Extract entity definitions from SQL statements in IR
        
        Args:
            ir_data: IR.json data with SQL statements
        
        Returns:
            List of entity definitions with fields
        """
        entities = {}
        
        # Find all SQL statements in IR
        sql_statements = self._find_sql_statements(ir_data)
        
        for sql_stmt in sql_statements:
            parsed_sql = sql_stmt.get('data', {}).get('parsed_sql', {})
            original_sql = sql_stmt.get('data', {}).get('original_sql', '') or ''
            tables = list(parsed_sql.get('tables', []))
            if original_sql:
                for t in self._extract_tables_from_sql_string(original_sql):
                    if t not in tables:
                        tables.append(t)
            
            for table_name in tables:
                if not is_plausible_db2_table_name(table_name):
                    continue
                if table_name not in entities:
                    # Extract columns for this table from all SQL statements
                    columns = self._extract_columns_for_table(
                        table_name, 
                        sql_statements,
                        ir_data
                    )
                    
                    entities[table_name] = {
                        'table_name': table_name,
                        'class_name': self.naming.to_pascal_case(table_name),
                        'columns': columns
                    }
        
        out = list(entities.values())
        for e in out:
            self._dedupe_entity_columns(e)
        return out
    
    def extract_dtos_from_ir(self, ir_data: dict) -> list:
        """
        Extract DTO definitions from DECLARE CURSOR statements
        
        Args:
            ir_data: IR.json data with SQL statements
        
        Returns:
            List of DTO definitions with fields
        """
        dtos = []
        
        # Find DECLARE CURSOR statements
        sql_statements = self._find_sql_statements(ir_data)
        
        for sql_stmt in sql_statements:
            sql_type = sql_stmt.get('data', {}).get('sql_type', '')
            
            if sql_type == 'DECLARE':
                # Extract columns from SELECT statement
                parsed_sql = sql_stmt.get('data', {}).get('parsed_sql', {})
                columns = parsed_sql.get('columns', [])
                
                # If parsed columns are empty, extract from original SQL
                if not columns:
                    original_sql = sql_stmt.get('data', {}).get('original_sql', '')
                    columns = self._extract_columns_from_sql_string(original_sql, 'DECLARE')
                
                if columns:
                    # Generate DTO name from cursor or use generic name
                    dto_name = self._generate_dto_name(sql_stmt, parsed_sql)
                    cursor_name = self._extract_cursor_name_from_sql(
                        sql_stmt.get('data', {}).get('original_sql', '')
                    )
                    
                    # Convert column names to field definitions
                    fields = []
                    for col in columns:
                        col_clean = self._sanitize_db_column_name(col)
                        if not col_clean:
                            continue
                        ck = col_clean.upper()
                        fields.append({
                            'name': ck,
                            'java_name': self.naming.to_camel_case(ck),
                            'type': self._infer_type_from_context(ck, sql_stmt, None),
                            'nullable': True
                        })
                    
                    dtos.append({
                        'class_name': dto_name,
                        'cursor_name': cursor_name,
                        'columns': fields,
                        'source_sql': sql_stmt.get('data', {}).get('original_sql', '')
                    })
        
        return dtos
    
    # ── FOR UPDATE detection regex ──────────────────────────────────
    _FOR_UPDATE_RE = re.compile(
        r'\bFOR\s+UPDATE\b', re.IGNORECASE,
    )

    def extract_repository_methods(
        self,
        ir_data: dict,
        entity_name: str = None,
        *,
        entity_catalog: list | None = None,
    ) -> list:
        """Extract custom repository methods from SQL operations.

        v1.3 behaviour (when *entity_catalog* is provided):
          1. For each SQL statement, extract the table name and call
             ``_resolve_table_to_entity`` to get the entity definition.
          2. Skip method derivation when the catalog is empty or the
             entity is not found (R6.3).
          3. For SELECT: determine single-row via ``_is_single_row_query``,
             generate ``findBy`` method.
          4. For DELETE: generate ``deleteBy`` method.
          5. For UPDATE: call ``_classify_update``, generate ``findBy``
             method, store classification on the method dict.
          6. Detect ``FOR UPDATE`` → set ``is_locked: True``.
          7. Deduplicate methods by signature (method_name + param types).
          8. Sort alphabetically by method_name (R7).

        Legacy behaviour (entity_catalog is None):
          Falls back to the v1.2 entity_name-based matching for backward
          compatibility with existing callers.

        Args:
            ir_data: IR.json data with SQL statements.
            entity_name: (legacy) Entity class name for v1.2-style matching.
            entity_catalog: List of entity definition dicts. When provided,
                enables v1.3 resolution and classification.

        Returns:
            List of method dicts, each containing:
              method_name, return_type, parameters, entity_name,
              is_locked, update_classification, sql_type, original_sql
        """
        # ── v1.3 path: entity-catalog-driven resolution ──────────────
        if entity_catalog is not None:
            return self._extract_methods_v13(
                ir_data, entity_catalog, target_entity=entity_name,
            )

        # ── Legacy v1.2 path (entity_name-based) ────────────────────
        return self._extract_methods_legacy(ir_data, entity_name or '')

    # ----------------------------------------------------------------
    # v1.3 implementation
    # ----------------------------------------------------------------
    def _extract_methods_v13(
        self, ir_data: dict, entity_catalog: list,
        target_entity: str | None = None,
    ) -> list:
        """Core v1.3 method-derivation logic."""
        if not entity_catalog:
            logger.warning(
                "Entity catalog is empty; skipping all method derivation (R6.3)."
            )
            return []

        methods: list[dict] = []
        sql_statements = self._find_sql_statements(ir_data)

        for sql_stmt in sql_statements:
            sql_type = sql_stmt.get('data', {}).get('sql_type', '')
            if sql_type not in ('SELECT', 'DELETE', 'UPDATE'):
                continue

            parsed_sql = sql_stmt.get('data', {}).get('parsed_sql', {})
            original_sql = sql_stmt.get('data', {}).get('original_sql', '') or ''

            # Determine the table name from the SQL statement
            tables = list(parsed_sql.get('tables', []))
            if original_sql:
                for t in self._extract_tables_from_sql_string(original_sql):
                    if t not in tables:
                        tables.append(t)
            if not tables:
                continue

            table_name = tables[0]

            # Resolve table → entity via catalog (R6.3: skip if not found)
            entity_def = self._resolve_table_to_entity(table_name, entity_catalog)
            if entity_def is None:
                continue

            resolved_entity_name = (
                entity_def.get('class_name')
                or entity_def.get('name')
                or self.naming.to_pascal_case(table_name)
            )

            # Skip if this method belongs to a different entity than requested
            if target_entity and resolved_entity_name != target_entity:
                continue

            # ── Composite PK telemetry (once per entity per program) ─
            program_name = sql_stmt.get('data', {}).get('program', '') or ''
            paragraph_name = sql_stmt.get('data', {}).get('paragraph') or sql_stmt.get('paragraph')
            line_number = sql_stmt.get('data', {}).get('line') or sql_stmt.get('line')
            self._maybe_record_composite_pk(entity_def, program_name)

            # ── Pattern detection (R9.1) ─────────────────────────────
            self._detect_patterns(
                original_sql, sql_type, parsed_sql,
                program=program_name,
                paragraph=paragraph_name,
                line=line_number,
                entity=resolved_entity_name,
                table=table_name,
            )

            # Extract WHERE columns (prefer sqlglot, fall back to regex)
            where_cols = list(parsed_sql.get('where_columns', []))
            if not where_cols:
                where_cols = self._extract_where_columns_regex(original_sql)

            if not where_cols:
                # No WHERE columns → cannot derive a meaningful method
                continue

            # Detect FOR UPDATE (R1.9)
            is_locked = bool(self._FOR_UPDATE_RE.search(original_sql))

            # Build method based on SQL type
            method: dict | None = None

            if sql_type == 'SELECT':
                method = self._build_find_method(
                    where_cols, parsed_sql, original_sql,
                    entity_def, resolved_entity_name,
                )
                if method:
                    method['sql_type'] = 'SELECT'
                    method['update_classification'] = None

            elif sql_type == 'DELETE':
                method = self._build_delete_method(
                    where_cols, entity_def, resolved_entity_name,
                )
                if method:
                    method['sql_type'] = 'DELETE'
                    method['update_classification'] = None

            elif sql_type == 'UPDATE':
                classification = self._classify_update(
                    parsed_sql, original_sql, entity_def,
                )
                # Emit bulk_update telemetry (R9.1)
                if classification == 'bulk' and self.complexity_inventory is not None:
                    self.complexity_inventory.record(PatternEvent(
                        pattern='bulk_update',
                        program=program_name,
                        paragraph=paragraph_name,
                        line=line_number,
                        entity=resolved_entity_name,
                        table=table_name,
                        sql_text=original_sql[:500],
                        context={'classification': 'bulk'},
                        severity='performance_hotspot',
                    ))
                method = self._build_find_method(
                    where_cols, parsed_sql, original_sql,
                    entity_def, resolved_entity_name,
                )
                if method:
                    method['sql_type'] = 'UPDATE'
                    method['update_classification'] = classification

            if method is not None:
                method['is_locked'] = is_locked
                method['original_sql'] = original_sql
                method['entity_name'] = resolved_entity_name
                methods.append(method)

        # Deduplicate by signature: method_name + parameter types (R7)
        methods = self._deduplicate_methods(methods)

        # Sort alphabetically by method_name (R7)
        methods.sort(key=lambda m: m.get('method_name', ''))

        return methods

    # ----------------------------------------------------------------
    # Legacy v1.2 implementation (preserved for backward compat)
    # ----------------------------------------------------------------
    def _extract_methods_legacy(
        self, ir_data: dict, entity_name: str,
    ) -> list:
        """Original v1.2 entity-name-based extraction."""
        methods = []
        sql_statements = self._find_sql_statements(ir_data)

        for sql_stmt in sql_statements:
            sql_type = sql_stmt.get('data', {}).get('sql_type', '')
            parsed_sql = sql_stmt.get('data', {}).get('parsed_sql', {})
            original_sql = sql_stmt.get('data', {}).get('original_sql', '')

            tables = parsed_sql.get('tables', [])
            entity_table = self.naming.to_snake_case(entity_name).upper()

            if entity_table not in tables:
                continue

            if sql_type == 'DELETE':
                columns = parsed_sql.get('columns', [])
                if not columns and original_sql:
                    columns = self._extract_columns_from_sql_string(
                        original_sql, 'DELETE',
                    )
                    parsed_sql = dict(parsed_sql)
                    parsed_sql['columns'] = columns
                method = self._generate_delete_method(parsed_sql)
                if method:
                    methods.append(method)

            elif sql_type == 'SELECT':
                method = self._generate_find_method(parsed_sql)
                if method:
                    methods.append(method)

        return methods

    # ----------------------------------------------------------------
    # v1.3 method builders
    # ----------------------------------------------------------------
    def _build_find_method(
        self,
        where_cols: list,
        parsed_sql: dict,
        original_sql: str,
        entity_def: dict,
        entity_name: str,
    ) -> dict | None:
        """Build a ``findBy`` method dict from WHERE columns.

        Determines return type via ``_is_single_row_query``.
        """
        if not where_cols:
            return None

        # Map WHERE columns to entity field info
        params = self._build_parameters(where_cols, entity_def)
        if not params:
            logger.warning(
                "All WHERE columns unmappable for entity '%s'; "
                "skipping method derivation.",
                entity_name,
            )
            return None

        # Compose method name: findBy<Col1>And<Col2>...
        method_name = 'findBy' + 'And'.join(
            self.naming.to_pascal_case(p['name']) for p in params
        )

        # Determine return type
        try:
            single_row = self._is_single_row_query(
                parsed_sql, original_sql, entity_def,
            )
        except ValueError:
            # Missing PK attribute — conservative multi-row default
            single_row = False

        return_type = (
            f"Optional<{entity_name}>" if single_row
            else f"List<{entity_name}>"
        )

        return {
            'method_name': method_name,
            'return_type': return_type,
            'parameters': params,
        }

    def _build_delete_method(
        self,
        where_cols: list,
        entity_def: dict,
        entity_name: str,
    ) -> dict | None:
        """Build a ``deleteBy`` method dict from WHERE columns."""
        if not where_cols:
            return None

        params = self._build_parameters(where_cols, entity_def)
        if not params:
            logger.warning(
                "All WHERE columns unmappable for entity '%s'; "
                "skipping deleteBy derivation.",
                entity_name,
            )
            return None

        method_name = 'deleteBy' + 'And'.join(
            self.naming.to_pascal_case(p['name']) for p in params
        )

        return {
            'method_name': method_name,
            'return_type': 'long',
            'parameters': params,
        }

    def _build_parameters(
        self, where_cols: list, entity_def: dict,
    ) -> list:
        """Map WHERE column names to parameter dicts ``{name, type}``.

        The parameter type is derived from the entity field definition
        (matching the repository's view of the entity), NOT from the
        COBOL host variable type. This ensures the method signature in
        the prompt matches the actual generated repository interface.

        Columns that cannot be mapped to an entity field are logged and
        skipped (R1.5).
        """
        fields = entity_def.get('columns') or entity_def.get('fields') or []
        # Build lookup: UPPER column name → field dict
        field_lookup: dict = {}
        for f in fields:
            col_name = (f.get('name') or '').strip().upper()
            if col_name:
                field_lookup[col_name] = f
            # Also index by column_name if present
            alt = (f.get('column_name') or '').strip().upper()
            if alt and alt not in field_lookup:
                field_lookup[alt] = f

        params: list[dict] = []
        seen: set = set()
        for col in where_cols:
            col_upper = col.strip().upper()
            if col_upper in seen:
                continue
            seen.add(col_upper)

            field = field_lookup.get(col_upper)
            if field:
                java_name = field.get('java_name') or self.naming.to_camel_case(col_upper)
                # Prefer java_type (DDL-enriched) over type (SQL-inferred)
                # to match the actual entity field type used by the repository
                java_type = (
                    field.get('java_type')
                    or field.get('type')
                    or self._infer_type_from_context(col_upper, {})
                )
                # Ensure wrapper types for JPA (primitives → wrappers)
                _wrapper = {
                    'int': 'Integer', 'long': 'Long', 'double': 'Double',
                    'float': 'Float', 'boolean': 'Boolean', 'short': 'Short',
                    'byte': 'Byte',
                }
                java_type = _wrapper.get(java_type, java_type)
                params.append({'name': java_name, 'type': java_type})
            else:
                logger.warning(
                    "WHERE column '%s' cannot be mapped to an entity field; "
                    "excluding from method parameters.",
                    col,
                )

        return params

    @staticmethod
    def _deduplicate_methods(methods: list) -> list:
        """Deduplicate methods by signature (method_name + parameter types).

        When duplicates exist, the first occurrence wins.
        """
        seen: set = set()
        deduped: list = []
        for m in methods:
            sig = (
                m.get('method_name', ''),
                tuple(p.get('type', '') for p in m.get('parameters', [])),
            )
            if sig not in seen:
                seen.add(sig)
                deduped.append(m)
        return deduped

    def extract_cursor_methods(self, ir_data: dict, dto_package: str = None) -> list:
        """
        Extract repository methods for DECLARE CURSOR statements.

        Returns a list of methods with:
        - repository_table: base table name to attach method to
        - name, return_type, parameters, query, native
        """
        methods = []
        sql_statements = self._find_sql_statements(ir_data)

        for sql_stmt in sql_statements:
            sql_type = sql_stmt.get('data', {}).get('sql_type', '')
            if sql_type != 'DECLARE':
                continue

            parsed_sql = sql_stmt.get('data', {}).get('parsed_sql', {})
            original_sql = sql_stmt.get('data', {}).get('original_sql', '') or ''
            tables = parsed_sql.get('tables', [])
            if original_sql:
                tables = list({*tables, *self._extract_tables_from_sql_string(original_sql)})

            if not tables:
                continue

            dto_name = self._generate_dto_name(sql_stmt, parsed_sql)
            dto_full_name = f"{dto_package}.{dto_name}" if dto_package else dto_name
            method_name = f"fetch{dto_name}"

            query = self._extract_cursor_query(original_sql)
            if not query:
                continue

            host_vars = parsed_sql.get('host_variables', [])
            parameters = []
            for host_var in host_vars:
                param_name = self.naming.to_camel_case(host_var)
                param_type = self._infer_type_from_context(host_var, sql_stmt, host_var)
                parameters.append({
                    'name': param_name,
                    'type': param_type
                })

            query, func_params = self._extract_sql_function_params(query)
            if func_params:
                parameters.extend(func_params)

            jpql_query = self._convert_cursor_sql_to_jpql(query, dto_full_name, tables)

            base_table = self._extract_primary_table_from_query(query) or (tables[0] if tables else None)
            if not base_table:
                continue

            methods.append({
                'repository_table': base_table,
                'name': method_name,
                'return_type': f"List<{dto_full_name}>",
                'parameters': parameters,
                'query': jpql_query,
                'native': False
            })

        return methods
    
    def _find_sql_statements(self, ir_data: dict) -> list:
        """Recursively find all SQL statements in IR"""
        sql_statements = []
        
        def traverse(obj):
            if isinstance(obj, dict):
                # Check if this is a SQL statement
                if obj.get('stype') == 'SQL':
                    sql_statements.append(obj)
                
                # Recurse into dict values
                for value in obj.values():
                    traverse(value)
            
            elif isinstance(obj, list):
                # Recurse into list items
                for item in obj:
                    traverse(item)
        
        traverse(ir_data)
        return sql_statements
    
    def _extract_columns_for_table(self, table_name: str, 
                                    sql_statements: list,
                                    ir_data: dict) -> list:
        """
        Extract all columns referenced for a specific table (100% dynamic)
        
        Extracts columns from INSERT, SELECT, DELETE statements
        Falls back to parsing original SQL if parsed_sql.columns is empty
        
        ENHANCED: Now extracts columns from WHERE, JOIN, ORDER BY, GROUP BY clauses
        """
        columns = {}
        
        for sql_stmt in sql_statements:
            parsed_sql = sql_stmt.get('data', {}).get('parsed_sql', {})
            original_sql = sql_stmt.get('data', {}).get('original_sql', '') or ''
            
            # Check tables from both parsed_sql AND original_sql (same as extract_entities_from_ir)
            tables = list(parsed_sql.get('tables', []))
            if original_sql:
                for t in self._extract_tables_from_sql_string(original_sql):
                    if t not in tables:
                        tables.append(t)
            
            if table_name not in tables:
                continue
            
            # Extract columns from this SQL statement
            sql_type = sql_stmt.get('data', {}).get('sql_type', '')
            cols = parsed_sql.get('columns', [])
            
            # If parsed columns are empty, try to extract from original SQL
            if not cols:
                original_sql = sql_stmt.get('data', {}).get('original_sql', '')
                cols = self._extract_columns_from_sql_string(original_sql, sql_type)
            
            # CRITICAL FIX #1: Extract columns from WHERE clause
            where_cols = self._extract_where_columns(original_sql, table_name)
            for wc in where_cols:
                sc = self._sanitize_db_column_name(wc)
                if sc:
                    cols.append(sc.upper())

            # CRITICAL FIX #1: Extract columns from JOIN conditions
            join_cols = self._extract_join_columns(original_sql, table_name)
            for jc in join_cols:
                sc = self._sanitize_db_column_name(jc)
                if sc:
                    cols.append(sc.upper())

            # CRITICAL FIX #1: Extract columns from ORDER BY clause
            orderby_cols = self._extract_orderby_columns(original_sql, table_name)
            for oc in orderby_cols:
                sc = self._sanitize_db_column_name(oc)
                if sc:
                    cols.append(sc.upper())

            # CRITICAL FIX #1: Extract columns from GROUP BY clause
            groupby_cols = self._extract_groupby_columns(original_sql, table_name)
            for gc in groupby_cols:
                sc = self._sanitize_db_column_name(gc)
                if sc:
                    cols.append(sc.upper())
            
            if sql_type == 'INSERT':
                # INSERT statements have explicit column list
                host_vars = parsed_sql.get('host_variables', [])
                original_sql = sql_stmt.get('data', {}).get('original_sql', '')
                insert_columns = cols
                insert_values = []
                if original_sql:
                    insert_columns, insert_values = self._extract_insert_columns_values(original_sql)
                
                # Map columns to host variables for type inference
                for i, col in enumerate(insert_columns):
                    if col not in columns:
                        # Try to infer type from corresponding host variable
                        host_var = None
                        if i < len(insert_values):
                            host_var = self._extract_host_var_from_value(insert_values[i])
                        if not host_var and i < len(host_vars):
                            host_var = host_vars[i]

                        cobol_type = self._infer_type_from_cobol_host_var(ir_data, host_var)
                        inferred_type = cobol_type or self._infer_type_from_context(col, sql_stmt, host_var)
                        columns[col] = {
                            'name': col,
                            'java_name': self.naming.to_camel_case(col),
                            'type': inferred_type,
                            'nullable': True
                        }
            
            elif sql_type == 'SELECT' or sql_type == 'DECLARE':
                # SELECT statements show which columns are used
                for col in cols:
                    col_clean = self._sanitize_db_column_name(col)
                    if not col_clean:
                        continue
                    ck = col_clean.upper()
                    if ck not in columns:
                        columns[ck] = {
                            'name': ck,
                            'java_name': self.naming.to_camel_case(ck),
                            'type': self._infer_type_from_context(ck, sql_stmt, None),
                            'nullable': True
                        }
            
            elif sql_type == 'DELETE':
                # DELETE might have WHERE clause with columns
                for col in cols:
                    col_clean = self._sanitize_db_column_name(col)
                    if not col_clean:
                        continue
                    ck = col_clean.upper()
                    if ck not in columns:
                        columns[ck] = {
                            'name': ck,
                            'java_name': self.naming.to_camel_case(ck),
                            'type': self._infer_type_from_context(ck, sql_stmt, None),
                            'nullable': True
                        }
        
        # Convert dict to list
        column_list = list(columns.values())
        
        # If no columns found, return empty list (don't add default ID)
        # The template will handle adding @Id field
        return column_list
    
    def _extract_where_columns(self, sql: str, table_name: str = None) -> list:
        """
        Extract column names from WHERE clause
        
        Handles patterns like:
        - SALE_DATE = CURRENT_DATE
        - CUSTOMER_ID = :host_var
        - AMOUNT > 1000
        - STATUS IN ('A', 'B')
        """
        if not sql:
            return []
        
        sql_upper = sql.upper()
        where_idx = sql_upper.find('WHERE')
        
        if where_idx == -1:
            return []
        
        # Extract WHERE clause (up to ORDER BY, GROUP BY, or end)
        where_clause = sql[where_idx + 5:]
        
        # Find end of WHERE clause
        for keyword in ['ORDER BY', 'GROUP BY', 'HAVING', 'UNION', 'EXCEPT', 'INTERSECT']:
            keyword_idx = where_clause.upper().find(keyword)
            if keyword_idx != -1:
                where_clause = where_clause[:keyword_idx]
                break
        
        # Extract column names using regex
        import re
        columns = []
        
        # Pattern: column_name <operator> value
        # Matches: SALE_DATE = CURRENT_DATE, AMOUNT > 1000, etc.
        patterns = [
            r'(\w+)\s*[=<>!]+',  # column = value, column > value, etc.
            r'(\w+)\s+IN\s*\(',  # column IN (...)
            r'(\w+)\s+BETWEEN',  # column BETWEEN x AND y
            r'(\w+)\s+LIKE',     # column LIKE pattern
            r'(\w+)\s+IS\s+NULL', # column IS NULL
            r'(\w+)\s+IS\s+NOT\s+NULL', # column IS NOT NULL
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, where_clause, flags=re.IGNORECASE)
            for match in matches:
                col = match.strip().upper()
                # Remove table alias if present (e.g., s.SALE_DATE -> SALE_DATE)
                if '.' in col:
                    col = col.split('.')[-1]
                # Skip SQL keywords
                if col not in ['AND', 'OR', 'NOT', 'NULL', 'TRUE', 'FALSE', 'CURRENT', 'DATE', 'TIME', 'TIMESTAMP']:
                    columns.append(col)
        
        return columns
    
    def _extract_join_columns(self, sql: str, table_name: str = None) -> list:
        """
        Extract column names from JOIN conditions
        
        Handles patterns like:
        - CUSTOMER_MASTER.CUSTOMER_ID = DAILY_SALES.CUSTOMER_ID
        - LEFT JOIN table ON a.id = b.id
        """
        if not sql:
            return []
        
        columns = []
        
        # Find all JOIN clauses
        import re
        # Pattern: JOIN table_name [alias] ON condition
        # Split by JOIN keyword and process each part
        parts = re.split(r'\bJOIN\b', sql, flags=re.IGNORECASE)
        
        for part in parts[1:]:  # Skip first part (before first JOIN)
            # Find the ON clause
            on_match = re.search(r'\bON\b\s+(.+?)(?:\bWHERE\b|\bGROUP\b|\bORDER\b|\bJOIN\b|\bUNION\b|;|$)', 
                                part, flags=re.IGNORECASE | re.DOTALL)
            
            if on_match:
                join_condition = on_match.group(1)
                
                # Extract column names from join condition
                # Pattern: table.column or alias.column
                col_pattern = r'(\w+)\.(\w+)'
                col_matches = re.findall(col_pattern, join_condition)
                
                for table_alias, col_name in col_matches:
                    col = col_name.strip().upper()
                    # Skip SQL keywords
                    if col not in ['AND', 'OR', 'NOT', 'ON']:
                        columns.append(col)
        
        return columns
    
    def _extract_orderby_columns(self, sql: str, table_name: str = None) -> list:
        """
        Extract column names from ORDER BY clause
        
        Handles patterns like:
        - ORDER BY CUSTOMER_ID
        - ORDER BY SALE_DATE DESC, AMOUNT ASC
        """
        if not sql:
            return []
        
        sql_upper = sql.upper()
        orderby_idx = sql_upper.find('ORDER BY')
        
        if orderby_idx == -1:
            return []
        
        # Extract ORDER BY clause (up to end or next clause)
        orderby_clause = sql[orderby_idx + 8:]
        
        # Find end of ORDER BY clause
        for keyword in ['LIMIT', 'OFFSET', 'FETCH', 'FOR UPDATE', 'UNION', ';']:
            keyword_idx = orderby_clause.upper().find(keyword)
            if keyword_idx != -1:
                orderby_clause = orderby_clause[:keyword_idx]
                break
        
        # Split by comma and extract column names
        columns = []
        parts = orderby_clause.split(',')
        
        for part in parts:
            # Remove ASC/DESC
            part = part.replace('ASC', '').replace('DESC', '').strip()
            # Remove table alias if present
            if '.' in part:
                part = part.split('.')[-1]
            
            col = part.strip().upper()
            if col and col not in ['ASC', 'DESC']:
                columns.append(col)
        
        return columns
    
    def _extract_groupby_columns(self, sql: str, table_name: str = None) -> list:
        """
        Extract column names from GROUP BY clause
        
        Handles patterns like:
        - GROUP BY CUSTOMER_ID
        - GROUP BY CUSTOMER_ID, SALE_DATE
        """
        if not sql:
            return []
        
        sql_upper = sql.upper()
        groupby_idx = sql_upper.find('GROUP BY')
        
        if groupby_idx == -1:
            return []
        
        # Extract GROUP BY clause (up to HAVING, ORDER BY, or end)
        groupby_clause = sql[groupby_idx + 8:]
        
        # Find end of GROUP BY clause
        for keyword in ['HAVING', 'ORDER BY', 'LIMIT', 'UNION', ';']:
            keyword_idx = groupby_clause.upper().find(keyword)
            if keyword_idx != -1:
                groupby_clause = groupby_clause[:keyword_idx]
                break
        
        # Split by comma and extract column names
        columns = []
        parts = groupby_clause.split(',')
        
        for part in parts:
            # Remove table alias if present
            if '.' in part:
                part = part.split('.')[-1]
            
            col = part.strip().upper()
            if col:
                columns.append(col)
        
        return columns
    
    def _split_by_comma_respecting_parens(self, text: str) -> list:
        """
        Split text by comma, but respect parentheses
        
        Example: "a, b, FUNC(x, y), c" -> ["a", "b", "FUNC(x, y)", "c"]
        """
        parts = []
        current = []
        paren_depth = 0
        
        for char in text:
            if char == '(':
                paren_depth += 1
                current.append(char)
            elif char == ')':
                paren_depth -= 1
                current.append(char)
            elif char == ',' and paren_depth == 0:
                # Top-level comma - split here
                parts.append(''.join(current))
                current = []
            else:
                current.append(char)
        
        # Add last part
        if current:
            parts.append(''.join(current))
        
        return parts

    def _extract_insert_columns_values(self, sql: str) -> (list, list):
        """Extract column and value lists from an INSERT statement."""
        if not sql:
            return [], []
        sql_upper = sql.upper()
        if 'INSERT' not in sql_upper or 'VALUES' not in sql_upper:
            return [], []

        # Extract columns between first ( and ) after INSERT INTO
        try:
            first_paren = sql_upper.find('(')
            first_close = sql_upper.find(')', first_paren + 1)
            col_segment = sql[first_paren + 1:first_close]
            columns = [c.strip().upper() for c in self._split_by_comma_respecting_parens(col_segment)]
        except Exception:
            columns = []

        # Extract values between VALUES ( ... )
        try:
            values_idx = sql_upper.find('VALUES')
            val_open = sql_upper.find('(', values_idx)
            val_close = sql_upper.find(')', val_open + 1)
            val_segment = sql[val_open + 1:val_close]
            values = [v.strip() for v in self._split_by_comma_respecting_parens(val_segment)]
        except Exception:
            values = []

        return columns, values

    def _extract_host_var_from_value(self, value_expr: str) -> str:
        """Extract COBOL host variable name from SQL value expression."""
        if not value_expr:
            return None
        import re
        match = re.search(r':([A-Z0-9_-]+)', value_expr, flags=re.IGNORECASE)
        if match:
            return match.group(1).upper()
        return None
    
    # ── Compiled regex for INTO :host-var clause stripping ──────────────
    # Matches  INTO :VAR1, :VAR2, ...  (with optional whitespace/commas)
    # Host-var names may contain hyphens (COBOL convention, e.g. :SQL-AVAILABLE-QTY).
    _INTO_CLAUSE_RE = re.compile(
        r'\bINTO\s+'           # INTO keyword + whitespace
        r'(:[A-Za-z][\w-]*'   # first host variable (:VAR or :VAR-NAME)
        r'(?:\s*,\s*:[A-Za-z][\w-]*)*)',  # optional additional host vars
        re.IGNORECASE,
    )

    @staticmethod
    def _strip_into_clause(sql_projection: str) -> tuple:
        """Strip the INTO :host-var list from a SELECT projection string.

        COBOL embedded SQL uses the form:
            SELECT COL1, COL2 INTO :VAR1, :VAR2 FROM TABLE

        The text between SELECT and FROM (the *projection*) may therefore
        contain ``INTO :VAR1, :VAR2`` which contaminates column extraction.

        Args:
            sql_projection: The text between SELECT and FROM (may contain
                an INTO clause).

        Returns:
            A 2-tuple ``(clean_projection, host_vars)`` where:
            - *clean_projection* has the INTO … segment removed.
            - *host_vars* is a list of host-variable names (without the
              leading colon), e.g. ``['VAR1', 'VAR2']``.  Empty list when
              no INTO clause is present.
        """
        match = SQLAnalyzer._INTO_CLAUSE_RE.search(sql_projection)
        if not match:
            return sql_projection, []

        # Extract host-variable names (strip leading colon)
        host_var_text = match.group(1)
        host_vars = [
            v.strip().lstrip(':')
            for v in host_var_text.split(',')
            if v.strip()
        ]

        # Remove the INTO … segment from the projection text
        clean = (
            sql_projection[:match.start()] +
            sql_projection[match.end():]
        ).strip()

        return clean, host_vars

    def _extract_columns_from_sql_string(self, sql: str, sql_type: str) -> list:
        """
        Extract column names from original SQL string (100% dynamic fallback)
        
        Handles cases where parsed_sql.columns is empty.

        For SELECT/DECLARE statements, any INTO :host-var clause is stripped
        before column parsing.  The extracted host-variable names are stored
        on ``self._last_into_host_vars`` so that downstream consumers
        (e.g. PromptBuilder) can pair projected columns with their target
        host variables.
        """
        # Reset per-call host-var cache
        self._last_into_host_vars: list = []

        if not sql:
            return []
        
        sql_upper = sql.upper()
        columns = []
        
        if sql_type == 'INSERT':
            # Extract from: INSERT INTO table (col1, col2, col3) VALUES (...)
            # Find the column list between first ( and )
            if '(' in sql_upper:
                # Get text between first ( and first )
                start = sql_upper.find('(')
                end = sql_upper.find(')', start)
                if start != -1 and end != -1:
                    col_text = sql[start+1:end]
                    # Split by comma and clean up
                    columns = [col.strip() for col in col_text.split(',')]
        
        elif sql_type == 'SELECT' or sql_type == 'DECLARE':
            # Extract from: SELECT col1, col2, col3 FROM ...
            # Find text between SELECT and FROM
            select_idx = sql_upper.find('SELECT')
            from_idx = sql_upper.find('FROM')
            if select_idx != -1 and from_idx != -1:
                col_text = sql[select_idx+6:from_idx]

                # ── Strip INTO :host-var clause before column parsing ──
                col_text, host_vars = self._strip_into_clause(col_text)
                self._last_into_host_vars = host_vars
                
                # Smart split by comma (respecting parentheses)
                raw_cols = self._split_by_comma_respecting_parens(col_text)
                
                for col in raw_cols:
                    col = col.strip()
                    
                    # Skip complex expressions with multiple functions
                    # e.g., COALESCE(SUM(s.SALE_AMOUNT), 0)
                    if col.upper().startswith('COALESCE') or col.upper().startswith('CASE'):
                        # Extract the main column from nested functions
                        # COALESCE(SUM(s.SALE_AMOUNT), 0) -> SALE_AMOUNT
                        # Find column references (word.word or just word)
                        col_matches = re.findall(r'(\w+\.\w+|\w+)', col)
                        for match in col_matches:
                            # Skip SQL keywords and numbers
                            if match.upper() not in ['COALESCE', 'SUM', 'AVG', 'COUNT', 'MAX', 'MIN', 'CASE', 'WHEN', 'THEN', 'ELSE', 'END', 'AS'] and not match.isdigit():
                                # Remove table alias
                                if '.' in match:
                                    match = match.split('.')[-1]
                                if match and match != '*':
                                    columns.append(match)
                                    break  # Only take first valid column from complex expression
                        continue
                    
                    # Extract column name from simple functions like SUM(col)
                    if '(' in col and ')' in col:
                        # Extract from inside parentheses
                        start = col.find('(')
                        end = col.rfind(')')
                        col = col[start+1:end].strip()
                    
                    # Remove table aliases like c.CUSTOMER_ID -> CUSTOMER_ID
                    if '.' in col:
                        col = col.split('.')[-1].strip()
                    
                    if col and col != '*' and not col.isdigit():
                        columns.append(col)
        
        elif sql_type == 'DELETE':
            # Extract from: DELETE FROM table WHERE col = value
            where_idx = sql_upper.find('WHERE')
            if where_idx != -1:
                where_clause = sql[where_idx+5:]
                # Extract column names from WHERE clause (simple extraction)
                # Look for patterns like: col = value, col < value, etc.
                # Find words before comparison operators
                matches = re.findall(r'(\w+)\s*[=<>!]', where_clause)
                columns = [m.strip() for m in matches if m.strip()]
        
        return columns
    
    def _infer_type_from_context(self, column_name: str, sql_stmt: dict, 
                                  host_var: str = None) -> str:
        """
        Infer Java type from column name, SQL context, and host variable (100% dynamic)
        
        Args:
            column_name: Column name from SQL
            sql_stmt: SQL statement dict
            host_var: Corresponding host variable name (if available)
        
        Returns:
            Java type string
        """
        col_upper = column_name.upper()
        
        # If we have a host variable, try to infer from it
        if host_var:
            host_upper = host_var.upper()
            
            # Host variable naming patterns
            if 'SALES' in host_upper or 'AMOUNT' in host_upper or 'AMT' in host_upper:
                return 'java.math.BigDecimal'
            elif 'RATE' in host_upper or 'PCT' in host_upper or 'PERCENT' in host_upper:
                return 'java.math.BigDecimal'
            elif 'COUNT' in host_upper or 'QTY' in host_upper or 'NUM' in host_upper:
                return 'Integer'
            elif 'DATE' in host_upper:
                return 'java.time.LocalDate'
            elif 'TIME' in host_upper:
                return 'java.time.LocalTime'
        
        # Type inference from column name patterns
        if 'DATE' in col_upper:
            return 'java.time.LocalDate'
        elif 'TIME' in col_upper:
            return 'java.time.LocalTime'
        elif 'TIMESTAMP' in col_upper:
            return 'java.time.LocalDateTime'
        elif any(keyword in col_upper for keyword in ['AMOUNT', 'AMT', 'SALES', 'PRICE', 'COST', 'TOTAL']):
            return 'java.math.BigDecimal'
        elif any(keyword in col_upper for keyword in ['RATE', 'PCT', 'PERCENT', 'DISCOUNT']):
            return 'java.math.BigDecimal'
        elif any(keyword in col_upper for keyword in ['COUNT', 'QTY', 'QUANTITY', 'NUM', 'NUMBER']):
            return 'Integer'
        elif any(keyword in col_upper for keyword in ['ID', 'CODE', 'KEY']):
            # IDs can be String or Long - check if numeric
            if 'NUM' in col_upper or 'NBR' in col_upper:
                return 'Long'
            return 'String'
        elif any(keyword in col_upper for keyword in ['NAME', 'DESC', 'DESCRIPTION', 'TEXT', 'COMMENT']):
            return 'String'
        elif any(keyword in col_upper for keyword in ['FLAG', 'IND', 'INDICATOR', 'STATUS']):
            # Single character flags
            if col_upper.endswith('_FLAG') or col_upper.endswith('_IND'):
                return 'String'
            return 'String'
        else:
            # Default to String for unknown types
            return 'String'

    def _infer_type_from_cobol_host_var(self, ir_data: dict, host_var: str) -> str:
        """Infer Java type from COBOL host variable definition."""
        if not ir_data or not host_var:
            return None
        data_model = ir_data.get('data_model', {})
        records = data_model.get('records', [])
        host_upper = host_var.upper()
        for record in records:
            for field in record.get('fields', []):
                if field.get('name', '').upper() == host_upper:
                    return self.type_mapper.map_field_type(field)
        return None

    def _extract_sql_function_params(self, query: str) -> (str, list):
        """Replace SQL date/time functions with JPQL params and return param list."""
        if not query:
            return query, []
        import re
        params = []
        updated = query

        replacements = [
            (r'\bCURRENT_DATE\b', 'businessDate', 'java.time.LocalDate'),
            (r'\bCURRENT_TIME\b', 'currentTime', 'java.time.LocalTime'),
            (r'\bCURRENT_TIMESTAMP\b', 'currentTimestamp', 'java.time.LocalDateTime'),
            (r'\bSYSDATE\b', 'currentTimestamp', 'java.time.LocalDateTime'),
            (r'\bGETDATE\(\)\b', 'currentTimestamp', 'java.time.LocalDateTime'),
            (r'\bNOW\(\)\b', 'currentTimestamp', 'java.time.LocalDateTime')
        ]

        for pattern, name, ptype in replacements:
            if re.search(pattern, updated, flags=re.IGNORECASE):
                updated = re.sub(pattern, f":{name}", updated, flags=re.IGNORECASE)
                if not any(p['name'] == name for p in params):
                    params.append({'name': name, 'type': ptype})

        return updated, params
    
    def _generate_dto_name(self, sql_stmt: dict, parsed_sql: dict) -> str:
        """
        Generate DTO name from cursor or tables (100% dynamic)
        
        Extracts cursor name from SQL statement dynamically
        """
        # Try to extract cursor name from original SQL
        original_sql = sql_stmt.get('data', {}).get('original_sql', '')
        
        if original_sql:
            # Look for "DECLARE <name> CURSOR" pattern
            # Handle various formats: DECLARE CUSTOMER_CURSOR, DECLARE C1, etc.
            sql_upper = original_sql.upper()
            
            # Split by whitespace and find DECLARE keyword
            tokens = sql_upper.split()
            
            for i, token in enumerate(tokens):
                if token == 'DECLARE' and i + 1 < len(tokens):
                    cursor_name = tokens[i + 1]
                    
                    # Remove common suffixes
                    cursor_name = cursor_name.replace('_CURSOR', '')
                    cursor_name = cursor_name.replace('-CURSOR', '')
                    cursor_name = cursor_name.replace('CURSOR', '')
                    
                    # If cursor name is NOT meaningful (just C1, C2, etc.), use table name instead
                    if len(cursor_name) <= 2 and cursor_name.startswith('C') and cursor_name[1:].isdigit():
                        # Cursor name is generic (C1, C2, etc.) - use table name
                        break
                    else:
                        # Cursor name is meaningful
                        return self.naming.to_pascal_case(cursor_name)
        
        # Fallback: Generate name from table + "Result"
        tables = parsed_sql.get('tables', [])
        if tables:
            # Use first table name
            table_name = tables[0]
            # Remove common prefixes/suffixes
            table_name = table_name.replace('_MASTER', '')
            table_name = table_name.replace('_TABLE', '')
            table_name = table_name.replace('_FILE', '')
            return self.naming.to_pascal_case(table_name) + 'Result'
        
        # Last resort: Use columns to generate meaningful name
        columns = parsed_sql.get('columns', [])
        if columns:
            # Use first column as hint
            first_col = columns[0]
            # Extract entity name from column (e.g., CUSTOMER_ID -> Customer)
            entity_name = first_col.split('_')[0]
            return self.naming.to_pascal_case(entity_name) + 'Result'
        
        # Absolute fallback: generic name
        return 'QueryResult'
    
    def _generate_delete_method(self, parsed_sql: dict) -> dict:
        """Generate deleteBy method from DELETE statement"""
        columns = parsed_sql.get('columns', [])
        
        if not columns:
            return None
        
        # Generate method name: deleteBy<Column>
        method_name = 'deleteBy' + self.naming.to_pascal_case(columns[0])
        
        return {
            'name': method_name,
            'return_type': 'long',
            'parameters': [{
                'name': self.naming.to_camel_case(columns[0]),
                'type': self._infer_type_from_context(columns[0], {})
            }]
        }

    def _extract_cursor_query(self, original_sql: str) -> str:
        """
        Extract the SELECT query from a DECLARE CURSOR statement.
        Returns SQL string without the DECLARE wrapper.
        """
        if not original_sql:
            return ""

        sql_upper = original_sql.upper()
        cursor_for_idx = sql_upper.find("CURSOR FOR")
        if cursor_for_idx == -1:
            return ""

        query = original_sql[cursor_for_idx + len("CURSOR FOR"):].strip()
        # Remove trailing END-EXEC or period artifacts if present
        query = query.replace("END-EXEC.", "").replace("END-EXEC", "").strip()
        return query

    def _convert_cursor_sql_to_jpql(self, query: str, dto_full_name: str, tables: list) -> str:
        """
        Convert a DECLARE CURSOR SQL SELECT into JPQL using entity and field names.
        """
        if not query:
            return ""

        sql_upper = query.upper()
        select_idx = sql_upper.find("SELECT")
        from_idx = sql_upper.find("FROM")
        if select_idx == -1 or from_idx == -1:
            return query

        select_expr = query[select_idx + len("SELECT"):from_idx].strip()
        from_clause = query[from_idx:].strip()

        # Replace table names with entity class names in FROM/JOIN
        for table in tables:
            entity_name = self.naming.to_pascal_case(table)
            from_clause = self._replace_word(from_clause, table, entity_name)

        # Fallback: replace FROM/JOIN targets even if tables list is incomplete
        import re
        def replace_from_join(match):
            keyword = match.group(1)
            table_name = match.group(2)
            entity = self.naming.to_pascal_case(table_name)
            return f"{keyword} {entity}"

        from_clause = re.sub(r'\b(FROM|JOIN)\s+(\w+)', replace_from_join, from_clause, flags=re.IGNORECASE)

        # Replace column names (alias.COLUMN -> alias.camelCase)
        select_expr = self._convert_aliased_columns(select_expr)
        from_clause = self._convert_aliased_columns(from_clause)

        return f"SELECT new {dto_full_name}({select_expr}) {from_clause}"

    def _convert_aliased_columns(self, text: str) -> str:
        import re

        def repl(match):
            alias = match.group(1)
            col = match.group(2)
            return f"{alias}.{self.naming.to_camel_case(col)}"

        return re.sub(r'(\b[a-zA-Z]\w*)\.(\w+)', repl, text)

    def _replace_word(self, text: str, word: str, replacement: str) -> str:
        import re
        return re.sub(rf'\\b{re.escape(word)}\\b', replacement, text, flags=re.IGNORECASE)
    
    def _generate_find_method(self, parsed_sql: dict) -> dict:
        """Generate findBy method from SELECT statement"""
        columns = parsed_sql.get('columns', [])
        
        if not columns:
            return None
        
        # JpaRepository already defines findAll(); emitting a raw ``List`` method
        # breaks Java syntax and compilation — skip until we generate typed List<T>.
        return None

    def _extract_tables_from_sql_string(self, sql: str) -> list:
        """Extract table names from SQL string (FROM/JOIN/INTO/UPDATE/DELETE)."""
        if not sql:
            return []
        sql_upper = sql.upper()
        import re
        tables = []
        seen = set()

        for pattern in [
            r'\bFROM\s+(\w+)',
            r'\bJOIN\s+(\w+)',
            r'\bUPDATE\s+(\w+)',
            r'\bINTO\s+(\w+)',
            r'\bDELETE\s+FROM\s+(\w+)'
        ]:
            for match in re.findall(pattern, sql_upper):
                table = match.strip()
                if table not in seen:
                    seen.add(table)
                    tables.append(table)

        return tables

    def _extract_cursor_name_from_sql(self, sql: str) -> str:
        """Extract cursor name from DECLARE or FETCH SQL."""
        if not sql:
            return None
        sql_upper = sql.upper()
        if 'DECLARE' in sql_upper:
            parts = sql_upper.split()
            if 'DECLARE' in parts:
                idx = parts.index('DECLARE')
                if idx + 1 < len(parts):
                    return parts[idx + 1].strip()
        if 'FETCH' in sql_upper:
            parts = sql_upper.split()
            if 'FETCH' in parts:
                idx = parts.index('FETCH')
                if idx + 1 < len(parts):
                    return parts[idx + 1].strip()
        return None

    def _extract_primary_table_from_query(self, query: str) -> str:
        """Extract the primary table name from a SELECT query (FROM clause)."""
        if not query:
            return None
        import re
        match = re.search(r'\bFROM\s+(\w+)', query, flags=re.IGNORECASE)
        if match:
            return match.group(1).upper()
        return None
    
    def detect_entity_relationships(self, ir_data: dict) -> dict:
        """
        Analyze SQL JOINs to detect entity relationships
        
        Returns:
            Dict mapping entity names to their relationships:
            {
                'CustomerMaster': [
                    {
                        'type': 'ONE_TO_MANY',
                        'target_entity': 'DailySales',
                        'join_column': 'CUSTOMER_ID',
                        'referenced_column': 'CUSTOMER_ID',
                        'field_name': 'dailySales'
                    }
                ]
            }
        """
        relationships = {}
        
        sql_statements = self._find_sql_statements(ir_data)
        
        for sql_stmt in sql_statements:
            original_sql = sql_stmt.get('data', {}).get('original_sql', '')
            
            if not original_sql:
                continue
            
            # Extract JOIN relationships
            join_relationships = self._extract_join_relationships(original_sql)
            
            for rel in join_relationships:
                left_table = rel['left_table']
                right_table = rel['right_table']
                left_column = rel['left_column']
                right_column = rel['right_column']
                
                # Convert table names to entity names
                left_entity = self.naming.to_pascal_case(left_table)
                right_entity = self.naming.to_pascal_case(right_table)
                
                # Determine relationship type based on column names
                # If column ends with _ID, it's likely a foreign key
                relationship_type = self._determine_relationship_type(
                    left_table, left_column, right_table, right_column
                )
                
                # Add relationship from left entity to right entity
                if left_entity not in relationships:
                    relationships[left_entity] = []
                
                relationships[left_entity].append({
                    'type': relationship_type,
                    'target_entity': right_entity,
                    'join_column': left_column,
                    'referenced_column': right_column,
                    'field_name': self.naming.to_camel_case(right_table) + 's' if relationship_type == 'ONE_TO_MANY' else self.naming.to_camel_case(right_table)
                })
                
                # Add inverse relationship from right entity to left entity
                if right_entity not in relationships:
                    relationships[right_entity] = []
                
                inverse_type = 'MANY_TO_ONE' if relationship_type == 'ONE_TO_MANY' else 'ONE_TO_MANY'
                
                relationships[right_entity].append({
                    'type': inverse_type,
                    'target_entity': left_entity,
                    'join_column': right_column,
                    'referenced_column': left_column,
                    'field_name': self.naming.to_camel_case(left_table)
                })
        
        return relationships
    
    def _extract_join_relationships(self, sql: str) -> list:
        """
        Extract JOIN relationships from SQL
        
        Returns list of dicts with:
        - left_table, left_column
        - right_table, right_column
        """
        if not sql:
            return []
        
        relationships = []
        
        import re
        # Pattern: JOIN table_name [alias] ON left.col = right.col
        # Split by JOIN keyword
        parts = re.split(r'\bJOIN\b', sql, flags=re.IGNORECASE)
        
        for part in parts[1:]:  # Skip first part (before first JOIN)
            # Find the ON clause
            on_match = re.search(
                r'\bON\b\s+(\w+)\.(\w+)\s*=\s*(\w+)\.(\w+)',
                part,
                flags=re.IGNORECASE
            )
            
            if on_match:
                left_alias = on_match.group(1)
                left_col = on_match.group(2).upper()
                right_alias = on_match.group(3)
                right_col = on_match.group(4).upper()
                
                # Extract table names from aliases
                # Look for: JOIN table_name alias
                table_match = re.search(
                    r'^\s*(\w+)\s+' + re.escape(right_alias),
                    part,
                    flags=re.IGNORECASE
                )
                
                if table_match:
                    right_table = table_match.group(1).upper()
                    
                    # Find left table by looking at FROM clause or previous JOINs
                    left_table = self._find_table_for_alias(sql, left_alias)
                    
                    if left_table:
                        relationships.append({
                            'left_table': left_table,
                            'left_column': left_col,
                            'right_table': right_table,
                            'right_column': right_col
                        })
        
        return relationships
    
    def _find_table_for_alias(self, sql: str, alias: str) -> str:
        """Find table name for a given alias in SQL"""
        import re
        
        # Pattern: FROM/JOIN table_name alias
        pattern = r'\b(?:FROM|JOIN)\s+(\w+)\s+' + re.escape(alias) + r'\b'
        match = re.search(pattern, sql, flags=re.IGNORECASE)
        
        if match:
            return match.group(1).upper()
        
        return None
    
    def _determine_relationship_type(self, left_table: str, left_column: str,
                                     right_table: str, right_column: str) -> str:
        """
        Determine relationship type based on column names and table names
        
        Heuristics:
        - If left_column ends with _ID and matches right_table name, it's MANY_TO_ONE
        - If right_column ends with _ID and matches left_table name, it's ONE_TO_MANY
        - Default to MANY_TO_ONE (most common in COBOL systems)
        """
        left_col_upper = left_column.upper()
        right_col_upper = right_column.upper()
        left_table_upper = left_table.upper()
        right_table_upper = right_table.upper()
        
        # Check if left column is a foreign key to right table
        # e.g., CUSTOMER_ID in DAILY_SALES references CUSTOMER_MASTER
        if '_ID' in left_col_upper:
            # Extract entity name from column (CUSTOMER_ID -> CUSTOMER)
            entity_name = left_col_upper.replace('_ID', '')
            
            # Check if it matches right table name
            if entity_name in right_table_upper or right_table_upper in entity_name:
                return 'MANY_TO_ONE'  # Many DAILY_SALES to one CUSTOMER_MASTER
        
        # Check if right column is a foreign key to left table
        if '_ID' in right_col_upper:
            entity_name = right_col_upper.replace('_ID', '')
            
            if entity_name in left_table_upper or left_table_upper in entity_name:
                return 'ONE_TO_MANY'  # One CUSTOMER_MASTER to many DAILY_SALES
        
        # Default: assume MANY_TO_ONE (most common)
        return 'MANY_TO_ONE'
    
    def identify_duplicate_fields(self, entities: list, relationships: dict) -> dict:
        """
        Identify fields that should be removed because they belong to related entities
        
        Args:
            entities: List of entity definitions
            relationships: Dict of entity relationships
        
        Returns:
            Dict mapping entity names to list of fields to remove:
            {
                'CustomerMaster': ['saleAmount', 'saleDate'],  # These belong to DailySales
                'DailySales': []
            }
        """
        fields_to_remove = {}
        
        # Build a map of which entity owns which fields
        entity_fields = {}
        for entity in entities:
            entity_name = entity['class_name']
            entity_fields[entity_name] = {
                col['name']: col for col in entity.get('columns', [])
            }
        
        # For each entity, check if it has fields that belong to related entities
        for entity in entities:
            entity_name = entity['class_name']
            fields_to_remove[entity_name] = []
            
            # Get relationships for this entity
            entity_rels = relationships.get(entity_name, [])
            
            for rel in entity_rels:
                # If this is a ONE_TO_MANY relationship, check for duplicate fields
                # Fields from the "many" side should not be in the "one" side
                if rel['type'] == 'ONE_TO_MANY':
                    target_entity = rel['target_entity']
                    
                    # Get fields from target entity (the "many" side)
                    target_fields = entity_fields.get(target_entity, {})
                    
                    # Check if current entity has fields that belong to target entity
                    current_fields = entity_fields.get(entity_name, {})
                    
                    for field_name, field_def in current_fields.items():
                        # Skip the join column itself (primary key)
                        if field_name.upper() == rel['join_column'].upper():
                            continue
                        
                        # Check if this field exists in target entity
                        if field_name in target_fields:
                            # This field should be removed from current entity
                            # It should be accessed via the relationship
                            fields_to_remove[entity_name].append(field_name)
        
        return fields_to_remove

