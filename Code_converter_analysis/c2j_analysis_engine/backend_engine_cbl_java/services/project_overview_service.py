"""
Project Overview Service - Aggregates all project-level data

Combines classification, SQL analysis, and other metrics into a
comprehensive project overview for the frontend dashboard.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple
from collections import defaultdict
from utils.system_logging import SystemLogger
from utils.project_display_name import normalize_project_display_name

logger = SystemLogger("services.project_overview")


class ProjectOverviewService:
    """Service for generating comprehensive project overview"""
    
    def __init__(self, output_dir: Path):
        """
        Initialize Project Overview Service
        
        Args:
            output_dir: Base output directory containing project folders
        """
        self.output_dir = Path(output_dir)
        self.logger = logger

    def _load_ir_entries(self, ir_files: List[Path]) -> List[Tuple[Path, Dict[str, Any]]]:
        """Load each IR.json once — all overview sections reuse this (optimization #1)."""
        entries: List[Tuple[Path, Dict[str, Any]]] = []
        for ir_file in ir_files:
            try:
                with open(ir_file, "r", encoding="utf-8") as f:
                    entries.append((ir_file, json.load(f)))
            except Exception as e:
                self.logger.error(f"Error reading {ir_file}: {e}")
        return entries
    
    def get_project_overview(self, project_identifier: str) -> Dict:
        """
        Get comprehensive project overview with all statistics
        
        Args:
            project_identifier: Name or UUID of the project
            
        Returns:
            Dictionary containing complete project overview
        """
        # Try to find project directory - could be by name or UUID
        project_dir = None
        project_name = None
        
        # Strategy 1: Try exact match by name
        candidate = self.output_dir / project_identifier / "analysis" / "analysis"
        if candidate.exists():
            project_dir = candidate
            project_name = project_identifier
            self.logger.info(f"Found project by exact name: {project_name}")
        else:
            # Strategy 2: Search for directories containing the UUID
            # UUIDs in project names are typically the last part after underscore
            # e.g., "discount_4e6adc84-b5fe-47cd-b75e-3131b9a40929"
            self.logger.info(f"Searching for project with identifier: {project_identifier}")
            
            for dir_path in self.output_dir.iterdir():
                if not dir_path.is_dir():
                    continue
                
                # Check if the UUID is in the directory name
                # Handle both full UUID and short UUID (first 8 chars)
                short_uuid = project_identifier.split('-')[0] if '-' in project_identifier else project_identifier
                
                if short_uuid in dir_path.name or project_identifier in dir_path.name:
                    candidate = dir_path / "analysis" / "analysis"
                    if candidate.exists():
                        project_dir = candidate
                        project_name = dir_path.name
                        self.logger.info(f"Found project by UUID match: {project_name}")
                        break
        
        if not project_dir or not project_dir.exists():
            # List available projects for debugging
            available = [d.name for d in self.output_dir.iterdir() if d.is_dir()]
            self.logger.error(f"Project not found. Available projects: {available}")
            raise FileNotFoundError(f"Project directory not found: {self.output_dir / project_identifier / 'analysis' / 'analysis'}")
        
        # Normalize to display name (e.g. test1_393df018 -> test1)
        project_name = normalize_project_display_name(project_name or project_identifier)
        
        # Find all IR files
        ir_files = list(project_dir.glob("batch_*/ir/IR.json"))
        
        # Find skipped/empty programs (have summary but no IR)
        skipped_programs = []
        for summary_dir in project_dir.glob("batch_*/summary"):
            program_dir = summary_dir.parent
            ir_dir = program_dir / "ir"
            if not ir_dir.exists() or not list(ir_dir.glob("IR.json")):
                # This program has a summary but no IR — check if it's a skipped file
                for summary_file in summary_dir.glob("*_program_summary.json"):
                    try:
                        with open(summary_file, 'r') as f:
                            summary_data = json.load(f)
                        if summary_data.get('status') == 'skipped':
                            skipped_programs.append(summary_data)
                    except Exception:
                        pass
        
        if not ir_files:
            return self._empty_overview(project_name)

        ir_entries = self._load_ir_entries(ir_files)
        if not ir_entries:
            return self._empty_overview(project_name)

        # One computation pass per section (no duplicate IR JSON parsing)
        stats = self._get_project_statistics(ir_entries)
        classification = self._get_classification_breakdown(ir_entries)
        sql_analysis = self._get_sql_analysis(ir_entries)
        table_usage = self._get_table_usage(ir_entries)
        data_flow = self._get_data_flow_insights_from_parts(table_usage, sql_analysis)
        recommendations = self._get_recommendations_from_parts(
            stats, sql_analysis, data_flow, classification
        )
        
        overview = {
            "project_name": project_name,
            "total_programs": len(ir_files) + len(skipped_programs),
            "analyzed_programs": len(ir_files),
            "project_statistics": stats,
            "classification_breakdown": classification,
            "sql_analysis": sql_analysis,
            "table_usage": table_usage,
            "data_flow_insights": data_flow,
            "recommendations": recommendations,
            "programs": self._get_programs_summary(ir_entries)
        }
        
        if skipped_programs:
            overview["skipped_programs"] = skipped_programs
        
        # Repo-level LLM summary (from Stage 6.7 background thread)
        project_base = project_dir.parent.parent
        repo_summary_path = project_base / "analysis" / "unified" / "repo_summary.json"
        
        if repo_summary_path.exists():
            try:
                with open(repo_summary_path, "r", encoding="utf-8") as f:
                    repo_data = json.load(f)
                overview["repo_summary"] = repo_data.get("repo_summary")
                overview["repo_summary_meta"] = {
                    "strategy_used": repo_data.get("strategy_used"),
                    "program_count": repo_data.get("program_count"),
                    "generated_at": repo_data.get("generated_at"),
                    "status": "ready",
                }
            except (json.JSONDecodeError, UnicodeDecodeError):
                # File exists but is partially written (background thread still writing)
                self.logger.info("Repo summary file exists but is incomplete — background generation in progress")
                overview["repo_summary"] = None
                overview["repo_summary_meta"] = {"status": "generating"}
            except Exception as e:
                self.logger.warning(f"Could not load repo summary from {repo_summary_path}: {e}")
                overview["repo_summary"] = None
                overview["repo_summary_meta"] = {"status": "error", "error": str(e)}
        else:
            # File doesn't exist — either background thread is still running,
            # or this project was analyzed before the background-thread feature.
            # If the unified dir already exists (analysis finished), generate on-demand
            # so legacy projects don't permanently show "generating".
            unified_dir = project_base / "analysis" / "unified"
            if unified_dir.exists():
                self.logger.info("Repo summary missing but analysis complete — generating on-demand")
                try:
                    from modules.batch.services.repo_summary_generator import generate_repo_summary
                    generate_repo_summary(project_base, project_name)
                except Exception as e:
                    self.logger.warning(f"On-demand repo summary generation failed: {e}")
                # Try reading the newly generated file
                if repo_summary_path.exists():
                    try:
                        with open(repo_summary_path, "r", encoding="utf-8") as f:
                            repo_data = json.load(f)
                        overview["repo_summary"] = repo_data.get("repo_summary")
                        overview["repo_summary_meta"] = {
                            "strategy_used": repo_data.get("strategy_used"),
                            "program_count": repo_data.get("program_count"),
                            "generated_at": repo_data.get("generated_at"),
                            "status": "ready",
                        }
                    except Exception as e:
                        self.logger.warning(f"Could not load on-demand repo summary: {e}")
                        overview["repo_summary"] = None
                        overview["repo_summary_meta"] = {"status": "error", "error": str(e)}
                else:
                    overview["repo_summary"] = None
                    overview["repo_summary_meta"] = {"status": "error", "error": "Generation failed"}
            else:
                # Analysis still in progress — background thread hasn't finished
                self.logger.info("Repo summary not yet available — background generation in progress")
                overview["repo_summary"] = None
                overview["repo_summary_meta"] = {"status": "generating"}
        
        return overview
    
    def _empty_overview(self, project_name: str) -> Dict:
        """Return empty overview structure"""
        return {
            "project_name": project_name,
            "total_programs": 0,
            "project_statistics": {},
            "classification_breakdown": {},
            "sql_analysis": {},
            "table_usage": {},
            "data_flow_insights": {},
            "recommendations": [],
            "programs": [],
            "repo_summary": None,
            "repo_summary_meta": None,
        }
    
    def _get_project_statistics(self, ir_entries: List[Tuple[Path, Dict[str, Any]]]) -> Dict:
        """Get basic project statistics"""
        stats = {
            "total_programs": len(ir_entries),
            "programs_with_sql": 0,
            "programs_with_db2": 0,
            "programs_with_vsam": 0,
            "programs_with_cics": 0,
            "programs_with_ims": 0,
            "programs_with_mq": 0
        }
        
        for ir_file, ir_data in ir_entries:
            try:
                # Check SQL
                sql_count = ir_data.get('metadata', {}).get('sql_statements', {}).get('count', 0)
                if sql_count > 0:
                    stats["programs_with_sql"] += 1
                
                # Check classification
                classification = ir_data.get('classification', {})
                data_access = classification.get('data_access', [])
                exec_env = classification.get('execution_environment', [])
                
                if 'DB2' in data_access:
                    stats["programs_with_db2"] += 1
                if 'VSAM' in data_access:
                    stats["programs_with_vsam"] += 1
                if 'CICS' in exec_env:
                    stats["programs_with_cics"] += 1
                if 'IMS' in exec_env:
                    stats["programs_with_ims"] += 1
                if 'MQ' in data_access:
                    stats["programs_with_mq"] += 1
                    
            except Exception as e:
                self.logger.error(f"Error processing {ir_file}: {e}")
                continue
        
        return stats
    
    def _get_classification_breakdown(self, ir_entries: List[Tuple[Path, Dict[str, Any]]]) -> Dict:
        """Get classification breakdown"""
        breakdown = {
            "execution_environment": defaultdict(int),
            "data_access": defaultdict(int),
            "functional_role": defaultdict(int),
            "programming_model": defaultdict(int),
            "hybrid": defaultdict(int)
        }
        
        for ir_file, ir_data in ir_entries:
            try:
                classification = ir_data.get('classification', {})
                
                # Execution environment
                for env in classification.get('execution_environment', []):
                    breakdown["execution_environment"][env] += 1
                
                # Data access
                for access in classification.get('data_access', []):
                    breakdown["data_access"][access] += 1
                
                # Functional role
                role = classification.get('functional_role', '')
                if role:
                    breakdown["functional_role"][role] += 1
                
                # Programming model
                model = classification.get('programming_model', '')
                if model:
                    breakdown["programming_model"][model] += 1
                
                # Hybrid
                for hyb in classification.get('hybrid', []):
                    breakdown["hybrid"][hyb] += 1
                    
            except Exception as e:
                self.logger.error(f"Error processing {ir_file}: {e}")
                continue
        
        # Convert defaultdict to regular dict
        return {
            "execution_environment": dict(breakdown["execution_environment"]),
            "data_access": dict(breakdown["data_access"]),
            "functional_role": dict(breakdown["functional_role"]),
            "programming_model": dict(breakdown["programming_model"]),
            "hybrid": dict(breakdown["hybrid"])
        }
    
    def _get_sql_analysis(self, ir_entries: List[Tuple[Path, Dict[str, Any]]]) -> Dict:
        """Get SQL analysis summary"""
        total_sql = 0
        all_types = set()
        all_tables = set()
        command_counts = defaultdict(int)
        all_statements = []  # Store actual SQL statements
        
        def extract_sql_from_statements(statements, program_name, paragraph_name):
            """Recursively extract SQL from statements (handles nested PERFORM, IF, etc.)"""
            results = []
            for stmt in statements:
                if stmt.get('stype') == 'SQL':
                    sql_data = stmt.get('data', {})
                    sql_statement = {
                        'program': program_name,
                        'paragraph': paragraph_name,
                        'type': sql_data.get('sql_type', 'UNKNOWN'),
                        'sql_text': sql_data.get('original_sql', ''),
                        'line': sql_data.get('line'),
                        'tables': sql_data.get('parsed_sql', {}).get('tables', []),
                        'host_variables': sql_data.get('parsed_sql', {}).get('host_variables', []),
                        'conversion_hint': sql_data.get('conversion_hint', '')
                    }
                    results.append(sql_statement)
                
                # Recursively check nested statements (IF/THEN/ELSE)
                if stmt.get('stype') == 'IF':
                    then_stmts = stmt.get('data', {}).get('then_statements', [])
                    else_stmts = stmt.get('data', {}).get('else_statements', [])
                    results.extend(extract_sql_from_statements(then_stmts, program_name, paragraph_name))
                    results.extend(extract_sql_from_statements(else_stmts, program_name, paragraph_name))
                
                # Recursively check PERFORM with inline statements
                if stmt.get('stype') == 'PERFORM':
                    inline_stmts = stmt.get('data', {}).get('inline_statements', [])
                    results.extend(extract_sql_from_statements(inline_stmts, program_name, paragraph_name))
            
            return results
        
        for ir_file, ir_data in ir_entries:
            program_name = ir_file.parent.parent.name.replace('batch_', '')
            
            try:
                sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
                total_sql += sql_meta.get('count', 0)
                
                types = sql_meta.get('types', [])
                all_types.update(types)
                
                tables = sql_meta.get('tables', [])
                all_tables.update(tables)
                
                for sql_type in types:
                    command_counts[sql_type] += 1
                
                # Extract actual SQL statements from control flow (with recursion)
                control_flow = ir_data.get('control_flow', {})
                paragraphs = control_flow.get('paragraphs', [])
                
                for paragraph in paragraphs:
                    paragraph_name = paragraph.get('name', 'Unknown')
                    statements = paragraph.get('statements', [])
                    extracted = extract_sql_from_statements(statements, program_name, paragraph_name)
                    all_statements.extend(extracted)
                
                # Also check for top-level statements (DATA DIVISION SQL)
                top_level_stmts = control_flow.get('statements', [])
                if top_level_stmts:
                    extracted = extract_sql_from_statements(top_level_stmts, program_name, 'DATA-DIVISION')
                    all_statements.extend(extracted)
                
                # If we're still missing statements, add them from the metadata
                # This captures SQL types that exist in metadata but not in control_flow
                extracted_types = set(s['type'] for s in all_statements if s['program'] == program_name)
                for sql_type in types:
                    if sql_type not in extracted_types:
                        # Create placeholder statement for missing SQL type
                        all_statements.append({
                            'program': program_name,
                            'paragraph': 'Declaration Section',
                            'type': sql_type,
                            'sql_text': f'{sql_type} (extracted from metadata)',
                            'line': None,
                            'tables': [],
                            'host_variables': [],
                            'conversion_hint': self._get_default_hint(sql_type)
                        })
                    
            except Exception as e:
                self.logger.error(f"Error processing {ir_file}: {e}")
                continue
        
        # Sort statements by line number (None values at end)
        all_statements.sort(key=lambda x: (x['program'], x['line'] or 99999))
        
        # Categorize commands
        categorized = self._categorize_sql_commands(command_counts)
        
        return {
            "total_statements": total_sql,
            "unique_command_types": len(all_types),
            "unique_tables": len(all_tables),
            "tables": sorted(list(all_tables)),
            "command_types": sorted(list(all_types)),
            "command_counts": dict(command_counts),
            "categorized_commands": categorized,
            "statements": all_statements  # Add actual SQL statements
        }
    
    def _get_default_hint(self, sql_type: str) -> str:
        """Get default conversion hint for SQL type"""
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
        return hints.get(sql_type, 'custom_query')
    
    def _categorize_sql_commands(self, command_counts: Dict) -> Dict:
        """Categorize SQL commands"""
        categories = {
            "DML": ["SELECT", "INSERT", "UPDATE", "DELETE"],
            "DDL": ["CREATE", "DROP", "ALTER", "TRUNCATE"],
            "TCL": ["COMMIT", "ROLLBACK"],
            "Connection": ["CONNECT", "DISCONNECT"],
            "Cursor": ["DECLARE", "OPEN", "FETCH", "CLOSE"],
            "Other": ["INCLUDE", "BEGIN", "END", "CALL", "MERGE"]
        }
        
        result = {}
        for category, commands in categories.items():
            found = {cmd: command_counts.get(cmd, 0) for cmd in commands if cmd in command_counts}
            if found:
                result[category] = found
        
        return result
    
    def _get_table_usage(self, ir_entries: List[Tuple[Path, Dict[str, Any]]]) -> Dict:
        """Get table usage summary"""
        table_usage = defaultdict(lambda: {
            'programs': set(),
            'operations': defaultdict(int)
        })
        
        for ir_file, ir_data in ir_entries:
            program_name = ir_file.parent.parent.name.replace('batch_', '')
            
            try:
                # Get SQL statements from control flow
                control_flow = ir_data.get('control_flow', {})
                paragraphs = control_flow.get('paragraphs', [])
                
                for paragraph in paragraphs:
                    statements = paragraph.get('statements', [])
                    
                    for stmt in statements:
                        if stmt.get('stype') == 'SQL':
                            sql_data = stmt.get('data', {})
                            parsed_sql = sql_data.get('parsed_sql', {})
                            
                            sql_type = sql_data.get('sql_type')
                            tables = parsed_sql.get('tables', [])
                            
                            for table in tables:
                                table_usage[table]['programs'].add(program_name)
                                
                                if sql_type in ['SELECT', 'INSERT', 'UPDATE', 'DELETE']:
                                    table_usage[table]['operations'][sql_type] += 1
                
            except Exception as e:
                self.logger.error(f"Error processing {ir_file}: {e}")
                continue
        
        # Format for output
        tables_list = []
        for table_name, usage_info in sorted(table_usage.items()):
            tables_list.append({
                "table_name": table_name,
                "programs": sorted(list(usage_info['programs'])),
                "operations": dict(usage_info['operations'])
            })
        
        return {
            "total_tables": len(tables_list),
            "tables": tables_list
        }
    
    def _get_data_flow_insights_from_parts(self, table_usage: Dict, sql_analysis: Dict) -> Dict:
        """Get data flow insights from precomputed table_usage + sql_analysis."""
        # Categorize tables
        read_only = []
        write_only = []
        read_write = []
        
        for table in table_usage['tables']:
            ops = table['operations']
            has_read = 'SELECT' in ops
            has_write = any(op in ops for op in ['INSERT', 'UPDATE', 'DELETE'])
            
            if has_read and has_write:
                read_write.append(table['table_name'])
            elif has_read:
                read_only.append(table['table_name'])
            elif has_write:
                write_only.append(table['table_name'])
        
        # Transaction management
        cmd_counts = sql_analysis['command_counts']
        has_commit = cmd_counts.get('COMMIT', 0) > 0
        has_rollback = cmd_counts.get('ROLLBACK', 0) > 0
        
        # Cursor usage
        cursor_ops = {
            'DECLARE': cmd_counts.get('DECLARE', 0),
            'OPEN': cmd_counts.get('OPEN', 0),
            'FETCH': cmd_counts.get('FETCH', 0),
            'CLOSE': cmd_counts.get('CLOSE', 0)
        }
        
        return {
            "read_only_tables": read_only,
            "write_only_tables": write_only,
            "read_write_tables": read_write,
            "transaction_management": {
                "has_commit": has_commit,
                "has_rollback": has_rollback,
                "commit_count": cmd_counts.get('COMMIT', 0),
                "rollback_count": cmd_counts.get('ROLLBACK', 0)
            },
            "cursor_usage": cursor_ops,
            "has_cursors": any(count > 0 for count in cursor_ops.values())
        }
    
    def _get_recommendations_from_parts(
        self,
        stats: Dict,
        sql_analysis: Dict,
        data_flow: Dict,
        classification: Dict,
    ) -> List[Dict]:
        """Generate recommendations from precomputed overview sections."""
        recommendations = []
        
        # DB2 recommendations
        if stats['programs_with_db2'] > 0:
            recommendations.append({
                "type": "success",
                "icon": "✅",
                "title": f"DB2 Database: {stats['programs_with_db2']} program(s) use DB2",
                "details": [
                    "Plan for DB2 to modern database migration",
                    f"Consider connection pooling for {stats['programs_with_db2']} program(s)"
                ]
            })
        
        # Table complexity
        table_count = sql_analysis['unique_tables']
        if table_count > 10:
            recommendations.append({
                "type": "warning",
                "icon": "⚠️",
                "title": f"High Table Count: {table_count} unique tables accessed",
                "details": [
                    "Consider data model documentation",
                    "Review table relationships and dependencies"
                ]
            })
        elif table_count > 0:
            recommendations.append({
                "type": "success",
                "icon": "✅",
                "title": f"Moderate Complexity: {table_count} tables accessed",
                "details": []
            })
        
        # SQL complexity
        total_sql = sql_analysis['total_statements']
        if total_sql > 50:
            recommendations.append({
                "type": "warning",
                "icon": "⚠️",
                "title": f"High SQL Usage: {total_sql} SQL statements",
                "details": [
                    "Consider ORM framework for Java migration",
                    "Plan for comprehensive database testing"
                ]
            })
        elif total_sql > 0:
            recommendations.append({
                "type": "success",
                "icon": "✅",
                "title": f"Moderate SQL Usage: {total_sql} statements",
                "details": []
            })
        
        # Transaction control
        if data_flow['transaction_management']['has_commit'] and data_flow['transaction_management']['has_rollback']:
            recommendations.append({
                "type": "success",
                "icon": "✅",
                "title": "Transaction Control: Explicit COMMIT/ROLLBACK found",
                "details": ["Preserve transaction boundaries in migration"]
            })
        
        # Cursor usage
        if data_flow['has_cursors']:
            cursor_count = data_flow['cursor_usage'].get('DECLARE', 0)
            recommendations.append({
                "type": "info",
                "icon": "🔍",
                "title": f"Cursor Usage: {cursor_count} cursor(s) declared",
                "details": [
                    "Consider converting to result set processing",
                    "May need pagination for large datasets"
                ]
            })
        
        # Legacy code
        legacy_count = classification['programming_model'].get('Legacy/Unstructured COBOL', 0)
        if legacy_count > 0:
            recommendations.append({
                "type": "warning",
                "icon": "⚠️",
                "title": f"Legacy Code: {legacy_count} program(s) use GO TO",
                "details": [
                    "Higher refactoring effort required",
                    "Consider code modernization before migration"
                ]
            })
        
        return recommendations
    
    def _get_programs_summary(self, ir_entries: List[Tuple[Path, Dict[str, Any]]]) -> List[Dict]:
        """Get summary of all programs"""
        programs = []
        
        for ir_file, ir_data in ir_entries:
            program_name = ir_file.parent.parent.name.replace('batch_', '')
            
            try:
                sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
                classification = ir_data.get('classification', {})
                
                programs.append({
                    "program_name": program_name,
                    "sql_count": sql_meta.get('count', 0),
                    "tables": sql_meta.get('tables', []),
                    "classification": classification
                })
                
            except Exception as e:
                self.logger.error(f"Error processing {ir_file}: {e}")
                continue
        
        return programs
