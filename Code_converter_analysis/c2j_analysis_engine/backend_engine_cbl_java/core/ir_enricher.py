"""
IR Enricher - Adds SQL metadata to IR.json
Part of the Analysis Engine

Enriches IR with:
- Inline SQL in control flow (existing)
- metadata.sql_statements summary (existing)
- metadata.dialects.db2 (SqlIR) for conversion: statements, cursors, transactions,
  host variables with usage, optional SQLGlot columns/joins/WHERE (Phase 1).
"""
from pathlib import Path
import re
import json
from typing import Dict, Any, List, Optional
from core.sql_extractor import SQLExtractor, SQLStatement
from core.complexity_analyzer import ComplexityAnalyzer
from utils.system_logging import SystemLogger

# Optional sqlglot enrichment — graceful fallback when unavailable
try:
    from core.sql_glot_enricher import enrich_sql_statement as _sqlglot_enrich, is_available as _sqlglot_available
except ImportError:
    def _sqlglot_available() -> bool:
        return False
    def _sqlglot_enrich(*_a: Any, **_kw: Any) -> Optional[Dict[str, Any]]:
        return None

logger = SystemLogger("core.ir_enricher")


class IREnricher:
    """Enriches IR with SQL metadata and complexity metrics"""
    
    def __init__(self):
        self.sql_extractor = SQLExtractor()
        self.complexity_analyzer = ComplexityAnalyzer()
        self.logger = logger
    
    def enrich_ir_with_sql(
        self, 
        ir_path: Path, 
        preprocessed_file: Path,
        output_path: Path = None,
        source_code: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Enrich IR.json with SQL metadata and complexity metrics
        
        Args:
            ir_path: Path to IR.json
            preprocessed_file: Path to preprocessed COBOL file
            output_path: Optional output path (defaults to ir_path)
            source_code: Optional source code for Halstead calculation
            
        Returns:
            Enriched IR dictionary
        """
        self.logger.info(f"Enriching IR with SQL metadata and complexity metrics")
        self.logger.info(f"  IR: {ir_path}")
        self.logger.info(f"  Preprocessed: {preprocessed_file}")
        
        # Load IR
        with open(ir_path, 'r', encoding='utf-8') as f:
            ir_data = json.load(f)
        
        # Ensure metadata exists
        if 'metadata' not in ir_data:
            ir_data['metadata'] = {}
        
        # Calculate complexity metrics (always, independent of SQL)
        try:
            if source_code is None:
                try:
                    with open(preprocessed_file, 'r', encoding='utf-8') as f:
                        source_code = f.read()
                except Exception as e:
                    self.logger.warning(f"Could not read source code for Halstead calculation: {e}")
                    source_code = ""
            
            complexity_metrics = self.complexity_analyzer.calculate_all_metrics(ir_data, source_code)
            ir_data["metadata"]["complexity"] = complexity_metrics
            
            self.logger.info(f"  ✓ Complexity metrics calculated:")
            self.logger.info(f"    - Cyclomatic: {complexity_metrics['cyclomatic']['normalized_score']} ({complexity_metrics['cyclomatic']['complexity_level']})")
            self.logger.info(f"    - Halstead: {complexity_metrics['halstead']['normalized_score']} ({complexity_metrics['halstead']['complexity_level']})")
            self.logger.info(f"    - Heuristic: {complexity_metrics['heuristic']['normalized_score']} ({complexity_metrics['heuristic']['complexity_level']})")
            self.logger.info(f"    - Composite Score: {complexity_metrics['composite_score']} ({complexity_metrics['overall_level']})")
            self.logger.info(f"    - Maintainability: {complexity_metrics['maintainability']['level']}")
        except Exception as e:
            self.logger.warning(f"Failed to calculate complexity metrics: {e}")
        
        # Extract SQL statements
        sql_statements = self.sql_extractor.extract_from_preprocessed(preprocessed_file)
        
        if not sql_statements:
            self.logger.info("  No SQL statements found to enrich")
            # Run authoritative type resolution before saving
            self._run_type_resolution(ir_data)
            # Save IR with complexity metrics even if no SQL
            output_path = output_path or ir_path
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(ir_data, f, indent=2)
                f.flush()
                import os
                os.fsync(f.fileno())
            # Issue 11: Optional compact IR
            try:
                from config.config_loader import get_config
                if get_config('compact_ir.enabled', False):
                    from core.ir_compacter import write_compact_ir
                    write_compact_ir(Path(output_path), ir_data)
            except Exception:
                pass
            return ir_data
        
        # Enrich IR statements
        used_lines = set()
        enriched_count = self._enrich_statements(ir_data, sql_statements, used_lines)

        # Insert unmatched SQL statements (no placeholders)
        inserted_count = self._insert_unmatched_sql(ir_data, sql_statements, used_lines, preprocessed_file)
        enriched_count += inserted_count
        
        # Add SQL summary to metadata
        sql_types = list(set(stmt.sql_type for stmt in sql_statements.values()))
        sql_tables = list(set(
            table 
            for stmt in sql_statements.values() 
            for table in stmt.tables
        ))
        
        ir_data['metadata']['sql_statements'] = {
            'count': len(sql_statements),
            'enriched_count': enriched_count,
            'types': sql_types,
            'tables': sql_tables
        }
        
        # Phase 1 (SQL first): Build SqlIR and emit metadata.dialects.db2 for conversion
        try:
            from core.sql_ir_builder import build_sql_ir_from_extractor_output, sql_ir_to_dict
            sql_ir = build_sql_ir_from_extractor_output(sql_statements, use_sqlglot=True)
            if 'dialects' not in ir_data['metadata']:
                ir_data['metadata']['dialects'] = {}
            ir_data['metadata']['dialects']['db2'] = sql_ir_to_dict(sql_ir)
            self.logger.info(f"  ✓ SqlIR (metadata.dialects.db2): {len(sql_ir.statements)} statements, {len(sql_ir.cursors)} cursors, {len(sql_ir.transactions)} transaction blocks")
        except Exception as e:
            self.logger.warning(f"  SqlIR build failed (dialects.db2 skipped): {e}")

        # Phase 4: Normalize CICS to metadata.dialects.cics (Rajesh-compatible shape)
        cics_commands = []
        cics_link_programs = []
        for line_num, stmt in sql_statements.items():
            if (stmt.sql_type or "").startswith("CICS_"):
                cics_commands.append({
                    "type": stmt.sql_type,
                    "line_number": line_num,
                    "original_sql": stmt.original_sql,
                })
                # Phase B: Extract link targets from LINK PROGRAM('name') / XCTL PROGRAM('name')
                raw = (stmt.original_sql or "").upper()
                for name in self._extract_cics_link_programs(raw):
                    cics_link_programs.append(name)
        # Deduplicate and normalize (uppercase)
        cics_link_programs = list(dict.fromkeys(p.upper() for p in cics_link_programs))
        if cics_commands or ir_data.get("uses_cics"):
            if "dialects" not in ir_data["metadata"]:
                ir_data["metadata"]["dialects"] = {}
            ir_data["metadata"]["dialects"]["cics"] = {
                "commands": cics_commands,
                "link_programs": cics_link_programs,
            }
            if cics_commands:
                self.logger.info(f"  ✓ CICS (metadata.dialects.cics): {len(cics_commands)} commands, {len(ir_data['metadata']['dialects']['cics']['link_programs'])} link targets")
        
        self.logger.info(f"✓ Enriched {enriched_count} statements with SQL metadata")
        self.logger.info(f"  SQL types: {', '.join(sql_types)}")
        self.logger.info(f"  Tables: {', '.join(sql_tables)}")
        
        # Run authoritative type resolution before saving
        self._run_type_resolution(ir_data)
        
        # Save enriched IR
        output_path = output_path or ir_path
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(ir_data, f, indent=2)
            f.flush()  # Ensure data is written to OS buffer
            import os
            os.fsync(f.fileno())  # Force write to disk

        # Issue 11: Optionally produce IR.compact.json for tooling
        try:
            from config.config_loader import get_config
            if get_config('compact_ir.enabled', False):
                from core.ir_compacter import write_compact_ir
                write_compact_ir(Path(output_path), ir_data)
        except Exception as e:
            self.logger.debug(f"Compact IR skip: {e}")
        
        self.logger.info(f"✓ Saved enriched IR to: {output_path}")
        
        return ir_data

    def _extract_cics_link_programs(self, raw_sql: str) -> List[str]:
        """Extract program names from CICS LINK PROGRAM('name') / XCTL PROGRAM('name')."""
        names = []
        # CICS: LINK PROGRAM('DB2ONLN') or PROGRAM("X") or PROGRAM(PROG-VAR)
        for m in re.finditer(r"PROGRAM\s*\(\s*['\"]?([A-Z0-9_-]+)", raw_sql.upper()):
            names.append(m.group(1))
        # Alternate: LINK(TRANSID, 'progname') or similar
        for m in re.finditer(r"(?:LINK|XCTL)\s*\(\s*[^,]*\s*,\s*['\"]?([A-Z0-9_-]+)", raw_sql.upper()):
            names.append(m.group(1))
        return names
    
    def _enrich_statements(
        self, 
        ir_data: Dict[str, Any], 
        sql_statements: Dict[int, SQLStatement],
        used_lines: set
    ) -> int:
        """
        Recursively enrich statements in IR
        
        Returns:
            Number of statements enriched
        """
        enriched_count = 0
        
        control_flow = ir_data.get('control_flow', {})
        paragraphs = control_flow.get('paragraphs', [])
        
        for paragraph in paragraphs:
            statements = paragraph.get('statements', [])
            enriched_count += self._enrich_statement_list(statements, sql_statements, used_lines)
        
        return enriched_count

    @staticmethod
    def _merge_sqlglot_where_columns(parsed_sql: Dict[str, Any], sql_stmt: SQLStatement) -> None:
        """Merge sqlglot ``where_columns`` into *parsed_sql* when available.

        If sqlglot is not installed or enrichment fails, *parsed_sql* is left
        unchanged — downstream consumers (SQLAnalyzer) fall back to regex
        extraction when the key is absent.
        """
        if not _sqlglot_available():
            return
        try:
            meta = _sqlglot_enrich(sql_stmt.original_sql, sql_stmt.sql_type or "")
        except Exception:
            return
        if meta and meta.get("where_columns"):
            parsed_sql["where_columns"] = meta["where_columns"]
    
    def _enrich_statement_list(
        self, 
        statements: List[Dict[str, Any]], 
        sql_statements: Dict[int, SQLStatement],
        used_lines: set
    ) -> int:
        """
        Enrich a list of statements
        
        Returns:
            Number of statements enriched
        """
        enriched_count = 0
        
        for stmt in statements:
            # Check if this is a SQL placeholder
            if stmt.get('stype') == 'DISPLAY':
                data = stmt.get('data', {})
                items = data.get('items', [])
                line = data.get('line')
                
                # Check if placeholder
                is_sql_placeholder = any(
                    '[SQL-PLACEHOLDER]' in str(item) or '[CICS-PLACEHOLDER]' in str(item)
                    for item in items
                )
                
                if is_sql_placeholder and line:
                    # Find corresponding SQL statement
                    if line in sql_statements:
                        sql_stmt = sql_statements[line]
                        # Issue 5: CICS vs SQL labeling - EXEC CICS blocks must be stype CICS
                        stype = 'CICS' if (sql_stmt.sql_type or '').upper().startswith('CICS_') else 'SQL'
                        stmt['stype'] = stype
                        parsed_sql = {
                            'operation': sql_stmt.sql_type,
                            'host_variables': sql_stmt.host_variables,
                            'tables': sql_stmt.tables,
                            'columns': sql_stmt.columns
                        }
                        # Merge sqlglot where_columns when available (R3)
                        self._merge_sqlglot_where_columns(parsed_sql, sql_stmt)
                        stmt['data'] = {
                            'sql_type': sql_stmt.sql_type,
                            'original_sql': sql_stmt.original_sql,
                            'parsed_sql': parsed_sql,
                            'line': line,
                            'conversion_hint': self._get_conversion_hint(sql_stmt)
                        }
                        
                        enriched_count += 1
                        used_lines.add(line)
                        self.logger.debug(f"    Enriched line {line}: {sql_stmt.sql_type}")
            
            # Recursively process nested statements (IF, PERFORM, etc.)
            if stmt.get('stype') == 'IF':
                then_stmts = stmt.get('data', {}).get('then_statements', [])
                else_stmts = stmt.get('data', {}).get('else_statements', [])
                enriched_count += self._enrich_statement_list(then_stmts, sql_statements, used_lines)
                enriched_count += self._enrich_statement_list(else_stmts, sql_statements, used_lines)
            
            # Handle PERFORM with inline statements
            if stmt.get('stype') == 'PERFORM':
                inline_stmts = stmt.get('data', {}).get('inline_statements', [])
                if inline_stmts:
                    enriched_count += self._enrich_statement_list(inline_stmts, sql_statements, used_lines)
        
        return enriched_count

    def _insert_unmatched_sql(
        self,
        ir_data: Dict[str, Any],
        sql_statements: Dict[int, SQLStatement],
        used_lines: set,
        preprocessed_file: Path
    ) -> int:
        """
        Insert SQL statements that weren't matched to placeholders.
        Uses preprocessed file to map line numbers to paragraph names.
        """
        unmatched = {line: stmt for line, stmt in sql_statements.items() if line not in used_lines}
        if not unmatched:
            return 0

        line_to_para = self._map_line_to_paragraph(preprocessed_file)
        paragraphs = {
            p.get('name'): p
            for p in ir_data.get('control_flow', {}).get('paragraphs', [])
        }

        inserted = 0
        for line, stmt in unmatched.items():
            para_name = line_to_para.get(line)
            if not para_name or para_name not in paragraphs:
                continue

            stype = 'CICS' if (stmt.sql_type or '').upper().startswith('CICS_') else 'SQL'
            parsed_sql = {
                'operation': stmt.sql_type,
                'host_variables': stmt.host_variables,
                'tables': stmt.tables,
                'columns': stmt.columns
            }
            # Merge sqlglot where_columns when available (R3)
            self._merge_sqlglot_where_columns(parsed_sql, stmt)
            stmt_dict = {
                'stype': stype,
                'data': {
                    'sql_type': stmt.sql_type,
                    'original_sql': stmt.original_sql,
                    'parsed_sql': parsed_sql,
                    'line': line,
                    'conversion_hint': self._get_conversion_hint(stmt)
                }
            }

            stmts = paragraphs[para_name].get('statements', [])
            insert_at = None
            for idx, existing in enumerate(stmts):
                existing_line = existing.get('data', {}).get('line')
                if isinstance(existing_line, int) and existing_line > line:
                    insert_at = idx
                    break
            if insert_at is None:
                stmts.append(stmt_dict)
            else:
                stmts.insert(insert_at, stmt_dict)
            inserted += 1

        return inserted

    def _map_line_to_paragraph(self, preprocessed_file: Path) -> Dict[int, str]:
        """
        Map preprocessed line numbers to the most recent paragraph name.
        """
        line_to_para = {}
        current_para = None
        para_pattern = re.compile(r'^\s*([A-Z0-9-]+)\.\s*$')

        try:
            with open(preprocessed_file, 'r', encoding='utf-8') as f:
                for line_num, line in enumerate(f, 1):
                    stripped = line.strip()
                    # Skip comments and blank lines
                    if not stripped or stripped.startswith('*') or stripped.startswith('*>'):
                        if current_para:
                            line_to_para[line_num] = current_para
                        continue
                    match = para_pattern.match(stripped.upper())
                    if match:
                        current_para = match.group(1)
                    if current_para:
                        line_to_para[line_num] = current_para
        except Exception as exc:
            self.logger.warning(f"Failed to build paragraph map: {exc}")

        return line_to_para
    
    def _get_conversion_hint(self, sql_stmt: SQLStatement) -> str:
        """Get conversion hint for SQL statement"""
        hints = {
            'CONNECT': 'spring_datasource_config',
            'DISCONNECT': 'spring_datasource_close',
            'COMMIT': 'spring_transaction_commit',
            'ROLLBACK': 'spring_transaction_rollback',
            'SELECT': 'repository_find_method',
            'INSERT': 'repository_save',
            'UPDATE': 'repository_save',
            'DELETE': 'repository_delete',
            'DECLARE': 'cursor_to_stream',
            'OPEN': 'cursor_to_stream',
            'FETCH': 'cursor_to_stream',
            'CLOSE': 'cursor_to_stream',
            'INCLUDE': 'ignore_sqlca',
            'BEGIN': 'ignore_declare_section',
            'END': 'ignore_declare_section'
        }
        
        # Handle CICS commands
        if sql_stmt.sql_type.startswith('CICS_'):
            return 'cics_to_rest_api'
        
        return hints.get(sql_stmt.sql_type, 'custom_query')

    # ── Authoritative Type Resolution (Req 5) ──────────────────────────

    @staticmethod
    def _parse_pic_clause(pic: str) -> dict:
        """Parse a COBOL PIC clause string and extract type information.

        Returns a dict with keys:
            has_x:       True if PIC contains X
            has_9:       True if PIC contains 9
            has_s:       True if PIC starts with S (signed)
            has_v:       True if PIC contains V (implicit decimal)
            total_digits: total count of 9s (expanding 9(n) notation)
            digits_after_v: count of 9s after V
        """
        if not pic:
            return {
                "has_x": False, "has_9": False, "has_s": False,
                "has_v": False, "total_digits": 0, "digits_after_v": 0,
            }

        upper = pic.upper().strip()

        has_s = upper.startswith("S")
        has_v = "V" in upper
        has_x = "X" in upper

        # Count digits by expanding 9(n) notation
        import re
        total_digits = 0
        digits_after_v = 0
        seen_v = False

        # Tokenize: each token is either a single char or CHAR(n)
        tokens = re.findall(r'[A-Z9]\(\d+\)|[A-Z9]', upper)
        for token in tokens:
            if token == "V":
                seen_v = True
                continue
            if token == "S":
                continue

            m = re.match(r'([A-Z9])\((\d+)\)', token)
            if m:
                ch, count = m.group(1), int(m.group(2))
            else:
                ch, count = token, 1

            if ch == "9":
                total_digits += count
                if seen_v:
                    digits_after_v += count

        has_9 = total_digits > 0

        return {
            "has_x": has_x,
            "has_9": has_9,
            "has_s": has_s,
            "has_v": has_v,
            "total_digits": total_digits,
            "digits_after_v": digits_after_v,
        }

    def _resolve_field_type(self, field_dict: dict) -> None:
        """Resolve the Java type for a single IR field dict in place.

        Priority:
        1. USAGE clause (COMP-3, COMP/COMP-4, COMP-5, COMP-2)
        2. PIC clause (X, 9, S9, V patterns)
        3. Fallback (String, naming_heuristic, 0.7)
        """
        usage = (field_dict.get("usage") or "").upper().strip()
        pic = field_dict.get("pic") or ""
        pic_info = self._parse_pic_clause(pic)

        # ── 1. USAGE clause resolution ──────────────────────────────
        if usage in ("COMP-3", "COMPUTATIONAL-3"):
            field_dict["java_type"] = "BigDecimal"
            field_dict["java_precision"] = pic_info["total_digits"] if pic_info["total_digits"] > 0 else None
            field_dict["java_scale"] = pic_info["digits_after_v"] if pic_info["total_digits"] > 0 else None
            field_dict["rounding_mode"] = "HALF_UP"
            field_dict["resolution_source"] = "usage_clause"
            field_dict["resolution_confidence"] = 1.0
            return

        if usage in ("COMP", "COMPUTATIONAL", "COMP-4", "COMPUTATIONAL-4",
                      "COMP-5", "COMPUTATIONAL-5"):
            digits = pic_info["total_digits"] if pic_info["total_digits"] > 0 else 0
            if digits > 9:
                field_dict["java_type"] = "Long"
            else:
                field_dict["java_type"] = "Integer"
            field_dict["resolution_source"] = "usage_clause"
            field_dict["resolution_confidence"] = 1.0
            return

        if usage in ("COMP-2", "COMPUTATIONAL-2"):
            field_dict["java_type"] = "Double"
            field_dict["resolution_source"] = "usage_clause"
            field_dict["resolution_confidence"] = 0.8
            self.logger.warning(
                f"Field '{field_dict.get('name', 'UNKNOWN')}': COMP-2 maps to Java Double. "
                "Floating-point arithmetic results may differ from COBOL behaviour. "
                "Manual review recommended."
            )
            return

        # ── 2. PIC clause resolution ────────────────────────────────
        if pic:
            # Any PIC containing V → BigDecimal
            if pic_info["has_v"]:
                field_dict["java_type"] = "BigDecimal"
                field_dict["java_precision"] = pic_info["total_digits"]
                field_dict["java_scale"] = pic_info["digits_after_v"]
                field_dict["resolution_source"] = "pic_clause"
                field_dict["resolution_confidence"] = 1.0
                return

            # PIC X → String
            if pic_info["has_x"]:
                field_dict["java_type"] = "String"
                field_dict["resolution_source"] = "pic_clause"
                field_dict["resolution_confidence"] = 1.0
                return

            # PIC 9 or S9 without V
            if pic_info["has_9"]:
                if pic_info["total_digits"] > 9:
                    field_dict["java_type"] = "Long"
                else:
                    field_dict["java_type"] = "Integer"
                field_dict["resolution_source"] = "pic_clause"
                field_dict["resolution_confidence"] = 1.0
                return

        # ── 3. Fallback ─────────────────────────────────────────────
        field_dict["java_type"] = "String"
        field_dict["resolution_source"] = "naming_heuristic"
        field_dict["resolution_confidence"] = 0.7

    def _collect_elementary_fields(self, structure: dict) -> list:
        """Recursively collect all elementary field dicts from a structure."""
        results = []
        if not isinstance(structure, dict):
            return results

        stype = structure.get("type", "")
        if stype == "field":
            results.append(structure)
        elif stype == "group":
            for child in structure.get("children", []):
                results.extend(self._collect_elementary_fields(child))
        else:
            # Handle flat field lists (fields key without type marker)
            for child in structure.get("children", []):
                results.extend(self._collect_elementary_fields(child))

        return results

    def _run_type_resolution(self, ir_data: dict) -> None:
        """Run authoritative type resolution pipeline.

        Calls resolve_types(), resolve_redefines(), and resolve_occurs()
        in order, after AST processing and before IR JSON output.
        Ensures ir_schema_version is set to 2.1.
        """
        try:
            from ir_schema.version import IR_SCHEMA_VERSION
            self.resolve_types(ir_data)
            self.resolve_redefines(ir_data)
            self.resolve_occurs(ir_data)
            ir_data['ir_schema_version'] = IR_SCHEMA_VERSION
            self.logger.info("  ✓ Authoritative type resolution complete")
        except Exception as e:
            self.logger.warning(f"  Type resolution failed: {e}")

    def resolve_types(self, ir_program: dict) -> dict:
        """Resolve Java types for every IRField in the IR program dict.

        Iterates all records and fields, applying USAGE clause, PIC clause,
        and fallback resolution rules. Modifies ir_program in place.

        Args:
            ir_program: The IR program dictionary (JSON-loaded).

        Returns:
            The same ir_program dict with type resolution fields populated.
        """
        data_model = ir_program.get("data_model", {})
        records = data_model.get("records", [])

        resolved_count = 0
        for record in records:
            if not isinstance(record, dict):
                continue

            structure = record.get("structure", {})
            fields = self._collect_elementary_fields(structure)

            for fd in fields:
                self._resolve_field_type(fd)
                resolved_count += 1

        self.logger.info(f"resolve_types: resolved {resolved_count} fields across {len(records)} records")
        return ir_program

    # ── REDEFINES Resolution (Req 6) ───────────────────────────────

    def _collect_all_nodes(self, structure: dict) -> list:
        """Recursively collect all field and group dicts from a structure."""
        results = []
        if not isinstance(structure, dict):
            return results

        stype = structure.get("type", "")
        if stype in ("field", "group"):
            results.append(structure)
        if stype == "group":
            for child in structure.get("children", []):
                results.extend(self._collect_all_nodes(child))
        elif structure.get("children"):
            for child in structure.get("children", []):
                results.extend(self._collect_all_nodes(child))

        return results

    @staticmethod
    def _build_interpretation_name(field_name: str) -> str:
        """Convert a COBOL field name like 'WS-DATE-FIELD' to PascalCase 'AsDateField'."""
        parts = field_name.replace("_", "-").split("-")
        pascal = "".join(p.capitalize() for p in parts if p)
        return f"As{pascal}"

    def _build_interpretations(self, node: dict) -> list:
        """Build redefines_interpretations for a field or group node.

        For a group node: one interpretation per distinct PIC layout among children.
        For an elementary field: one interpretation from the field itself.
        """
        interpretations = []
        seen_layouts = set()

        if node.get("type") == "group":
            children = self._collect_elementary_fields(node)
            for child in children:
                pic = child.get("pic") or ""
                layout = pic if pic else "GROUP"
                if layout in seen_layouts:
                    continue
                seen_layouts.add(layout)
                interpretations.append({
                    "interpretation_name": self._build_interpretation_name(child.get("name", "UNKNOWN")),
                    "java_type": child.get("java_type", "String"),
                    "field_layout": layout,
                })
        else:
            # Elementary field
            pic = node.get("pic") or ""
            layout = pic if pic else "UNKNOWN"
            interpretations.append({
                "interpretation_name": self._build_interpretation_name(node.get("name", "UNKNOWN")),
                "java_type": node.get("java_type", "String"),
                "field_layout": layout,
            })

        return interpretations

    def resolve_redefines(self, ir_program: dict) -> dict:
        """Resolve REDEFINES overlay information for all fields/groups.

        For each field/group with a ``redefines`` clause:
        - Sets ``redefines_target`` to the name of the redefined field.
        - Builds ``redefines_interpretations`` with one entry per distinct
          PIC layout containing ``interpretation_name``, ``java_type``, and
          ``field_layout``.
        - Detects circular REDEFINES chains via a visited-set traversal.
          On cycle detection: logs WARNING, sets ``resolution_confidence``
          to 0.0 for each field in the cycle, and skips further processing.

        Modifies *ir_program* in place and returns it.
        """
        data_model = ir_program.get("data_model", {})
        records = data_model.get("records", [])

        for record in records:
            if not isinstance(record, dict):
                continue

            structure = record.get("structure", {})
            all_nodes = self._collect_all_nodes(structure)

            # Build name → node lookup
            name_lookup: dict = {}
            for node in all_nodes:
                name = node.get("name")
                if name:
                    name_lookup[name] = node

            # Detect circular REDEFINES chains first
            circular_fields: set = set()
            for node in all_nodes:
                redefines_raw = node.get("redefines")
                if not redefines_raw:
                    continue

                # Walk the redefines chain to detect cycles
                visited = []
                current_name = node.get("name")
                visited.append(current_name)
                target_name = redefines_raw

                while target_name:
                    if target_name in visited:
                        # Cycle detected — all names in visited + target_name
                        cycle_names = visited + [target_name]
                        circular_fields.update(visited)
                        circular_fields.add(target_name)
                        self.logger.warning(
                            f"Circular REDEFINES chain detected: {' -> '.join(cycle_names)}"
                        )
                        break
                    visited.append(target_name)
                    target_node = name_lookup.get(target_name)
                    if target_node:
                        target_name = target_node.get("redefines")
                    else:
                        break

            # Set resolution_confidence = 0.0 for all circular fields
            for node in all_nodes:
                if node.get("name") in circular_fields:
                    node["resolution_confidence"] = 0.0

            # Process non-circular REDEFINES
            processed_count = 0
            for node in all_nodes:
                redefines_raw = node.get("redefines")
                if not redefines_raw:
                    continue

                # Skip circular fields
                if node.get("name") in circular_fields:
                    continue

                node["redefines_target"] = redefines_raw
                node["redefines_interpretations"] = self._build_interpretations(node)
                processed_count += 1

            if processed_count > 0:
                self.logger.info(
                    f"resolve_redefines: processed {processed_count} REDEFINES "
                    f"in record '{record.get('name', 'UNKNOWN')}'"
                )

        return ir_program

    # ── OCCURS Resolution (Req 7) ──────────────────────────────────

    def resolve_occurs(self, ir_program: dict) -> dict:
        """Resolve OCCURS array metadata for all fields and groups.

        For each field/group with OCCURS:
        - Variable OCCURS (``occurs_depending`` set): sets ``occurs_max``
          to the max value and ``occurs_depending_on`` to the controlling
          field name.  If the controlling field is not found in the same
          record, logs WARNING and sets ``resolution_confidence = 0.5``.
        - Fixed OCCURS (``occurs`` set, no ``occurs_depending``): sets
          ``occurs_max`` to the value and leaves ``occurs_depending_on``
          as ``None``.

        Handles both IRField and IRFieldGroup nodes.
        Modifies *ir_program* in place and returns it.
        """
        data_model = ir_program.get("data_model", {})
        records = data_model.get("records", [])

        for record in records:
            if not isinstance(record, dict):
                continue

            structure = record.get("structure", {})
            all_nodes = self._collect_all_nodes(structure)

            # Build a set of field names in this record for controlling-field lookup
            field_names = {
                node.get("name")
                for node in all_nodes
                if node.get("name")
            }

            processed_count = 0
            for node in all_nodes:
                occurs_depending = node.get("occurs_depending")
                occurs_raw = node.get("occurs")

                if occurs_depending:
                    # Variable OCCURS: OCCURS x TO y DEPENDING ON z
                    # occurs_depending stores the controlling field name (z)
                    # occurs stores the max value (y)
                    max_val = occurs_raw if occurs_raw is not None else None
                    node["occurs_max"] = max_val
                    node["occurs_depending_on"] = occurs_depending

                    # Verify controlling field exists in same record
                    if occurs_depending not in field_names:
                        self.logger.warning(
                            f"Field '{node.get('name', 'UNKNOWN')}': "
                            f"OCCURS DEPENDING ON controlling field "
                            f"'{occurs_depending}' not found in record "
                            f"'{record.get('name', 'UNKNOWN')}'"
                        )
                        node["resolution_confidence"] = 0.5

                    processed_count += 1

                elif occurs_raw is not None:
                    # Fixed OCCURS: OCCURS n TIMES
                    node["occurs_max"] = occurs_raw
                    node["occurs_depending_on"] = None
                    processed_count += 1

            if processed_count > 0:
                self.logger.info(
                    f"resolve_occurs: processed {processed_count} OCCURS "
                    f"in record '{record.get('name', 'UNKNOWN')}'"
                )

        return ir_program


