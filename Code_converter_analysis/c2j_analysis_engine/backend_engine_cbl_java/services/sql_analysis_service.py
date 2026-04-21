"""
SQL Analysis Service - Aggregates SQL analysis data from IR files

This service reads IR.json files and provides aggregated SQL analysis
for display in the frontend SQL Analysis Dashboard.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional
from collections import defaultdict
from shared.utils.logging_utils import get_logger

logger = get_logger(__name__)


class SQLAnalysisService:
    """Service for aggregating and analyzing SQL data from IR files"""
    
    def __init__(self, output_dir: Path):
        """
        Initialize SQL Analysis Service
        
        Args:
            output_dir: Base output directory containing project folders
        """
        self.output_dir = Path(output_dir)
        self.logger = logger
    
    def get_project_sql_analysis(self, project_name: str) -> Dict:
        """
        Get aggregated SQL analysis for entire project
        
        Args:
            project_name: Name of the project
            
        Returns:
            Dictionary containing:
            - project_name: str
            - total_sql_statements: int
            - programs_with_sql: int
            - total_programs: int
            - unique_sql_types: List[str]
            - unique_tables: List[str]
            - programs: List[Dict] - per-program SQL data
        """
        project_dir = self.output_dir / project_name / "analysis" / "analysis"
        
        if not project_dir.exists():
            raise FileNotFoundError(f"Project directory not found: {project_dir}")
        
        # Find all IR files
        ir_files = list(project_dir.glob("batch_*/ir/IR.json"))
        
        if not ir_files:
            return {
                "project_name": project_name,
                "total_sql_statements": 0,
                "programs_with_sql": 0,
                "total_programs": 0,
                "unique_sql_types": [],
                "unique_tables": [],
                "programs": []
            }
        
        # Aggregate data
        total_sql_statements = 0
        programs_with_sql = 0
        all_sql_types = set()
        all_tables = set()
        programs_data = []
        
        for ir_file in ir_files:
            program_name = ir_file.parent.parent.name.replace('batch_', '')
            
            try:
                with open(ir_file, 'r') as f:
                    ir_data = json.load(f)
                
                sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
                sql_count = sql_meta.get('count', 0)
                sql_types = sql_meta.get('types', [])
                sql_tables = sql_meta.get('tables', [])
                
                if sql_count > 0:
                    programs_with_sql += 1
                    total_sql_statements += sql_count
                    all_sql_types.update(sql_types)
                    all_tables.update(sql_tables)
                
                # Get classification if available
                classification = ir_data.get('classification', {})
                
                programs_data.append({
                    "program_name": program_name,
                    "sql_count": sql_count,
                    "sql_types": sql_types,
                    "tables": sql_tables,
                    "classification": classification
                })
                
            except Exception as e:
                self.logger.error(f"Error reading IR file {ir_file}: {e}")
                continue
        
        return {
            "project_name": project_name,
            "total_sql_statements": total_sql_statements,
            "programs_with_sql": programs_with_sql,
            "total_programs": len(ir_files),
            "unique_sql_types": sorted(list(all_sql_types)),
            "unique_tables": sorted(list(all_tables)),
            "programs": programs_data
        }
    
    def get_program_sql_analysis(self, project_name: str, program_name: str) -> Dict:
        """
        Get detailed SQL analysis for a specific program
        
        Args:
            project_name: Name of the project
            program_name: Name of the program
            
        Returns:
            Dictionary containing:
            - program_name: str
            - sql_statements: List[Dict] - detailed SQL statement info
            - summary: Dict - summary statistics
        """
        ir_file = self.output_dir / project_name / "analysis" / "analysis" / f"batch_{program_name}" / "ir" / "IR.json"
        
        if not ir_file.exists():
            raise FileNotFoundError(f"IR file not found: {ir_file}")
        
        with open(ir_file, 'r') as f:
            ir_data = json.load(f)
        
        # Extract SQL statements from control flow
        sql_statements = []
        control_flow = ir_data.get('control_flow', {})
        paragraphs = control_flow.get('paragraphs', [])
        
        for paragraph in paragraphs:
            para_name = paragraph.get('name', '')
            statements = paragraph.get('statements', [])
            
            for stmt in statements:
                if stmt.get('stype') == 'SQL':
                    sql_data = stmt.get('data', {})
                    parsed_sql = sql_data.get('parsed_sql', {})
                    
                    sql_statements.append({
                        "paragraph": para_name,
                        "line": sql_data.get('line'),
                        "sql_type": sql_data.get('sql_type'),
                        "original_sql": sql_data.get('original_sql', ''),
                        "operation": parsed_sql.get('operation'),
                        "tables": parsed_sql.get('tables', []),
                        "columns": parsed_sql.get('columns', []),
                        "host_variables": parsed_sql.get('host_variables', []),
                        "conversion_hint": sql_data.get('conversion_hint')
                    })
        
        # Get metadata summary
        sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
        
        return {
            "program_name": program_name,
            "sql_statements": sql_statements,
            "summary": {
                "total_count": sql_meta.get('count', 0),
                "enriched_count": sql_meta.get('enriched_count', 0),
                "types": sql_meta.get('types', []),
                "tables": sql_meta.get('tables', [])
            }
        }
    
    def get_table_usage_analysis(self, project_name: str) -> Dict:
        """
        Get table usage analysis (which programs access which tables)
        
        Args:
            project_name: Name of the project
            
        Returns:
            Dictionary containing:
            - total_tables: int
            - tables: List[Dict] - per-table usage info
        """
        project_dir = self.output_dir / project_name / "analysis" / "analysis"
        
        if not project_dir.exists():
            raise FileNotFoundError(f"Project directory not found: {project_dir}")
        
        # Find all IR files
        ir_files = list(project_dir.glob("batch_*/ir/IR.json"))
        
        # Track table usage
        table_usage = defaultdict(lambda: {
            'programs': set(),
            'operations': defaultdict(int),
            'total_accesses': 0
        })
        
        for ir_file in ir_files:
            program_name = ir_file.parent.parent.name.replace('batch_', '')
            
            try:
                with open(ir_file, 'r') as f:
                    ir_data = json.load(f)
                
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
                                table_usage[table]['total_accesses'] += 1
                                
                                # Track operation type
                                if sql_type in ['SELECT', 'INSERT', 'UPDATE', 'DELETE']:
                                    table_usage[table]['operations'][sql_type] += 1
                
            except Exception as e:
                self.logger.error(f"Error reading IR file {ir_file}: {e}")
                continue
        
        # Convert to list format
        tables_list = []
        for table_name, usage_info in sorted(table_usage.items()):
            # Determine access pattern
            has_read = usage_info['operations'].get('SELECT', 0) > 0
            has_write = any(usage_info['operations'].get(op, 0) > 0 
                           for op in ['INSERT', 'UPDATE', 'DELETE'])
            
            if has_read and has_write:
                access_pattern = 'read-write'
            elif has_read:
                access_pattern = 'read-only'
            elif has_write:
                access_pattern = 'write-only'
            else:
                access_pattern = 'unknown'
            
            tables_list.append({
                "table_name": table_name,
                "programs": sorted(list(usage_info['programs'])),
                "program_count": len(usage_info['programs']),
                "total_accesses": usage_info['total_accesses'],
                "operations": dict(usage_info['operations']),
                "access_pattern": access_pattern
            })
        
        return {
            "total_tables": len(tables_list),
            "tables": tables_list
        }
    
    def get_sql_command_breakdown(self, project_name: str) -> Dict:
        """
        Get SQL command breakdown with counts and percentages
        
        Args:
            project_name: Name of the project
            
        Returns:
            Dictionary containing:
            - total_commands: int
            - unique_command_types: int
            - commands: List[Dict] - per-command breakdown
            - categories: Dict - commands grouped by category
        """
        project_dir = self.output_dir / project_name / "analysis" / "analysis"
        
        if not project_dir.exists():
            raise FileNotFoundError(f"Project directory not found: {project_dir}")
        
        # Find all IR files
        ir_files = list(project_dir.glob("batch_*/ir/IR.json"))
        
        # Track command counts
        command_counts = defaultdict(int)
        total_commands = 0
        
        for ir_file in ir_files:
            try:
                with open(ir_file, 'r') as f:
                    ir_data = json.load(f)
                
                sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
                sql_types = sql_meta.get('types', [])
                
                for sql_type in sql_types:
                    command_counts[sql_type] += 1
                    total_commands += 1
                
            except Exception as e:
                self.logger.error(f"Error reading IR file {ir_file}: {e}")
                continue
        
        # Categorize commands
        dml_commands = ['SELECT', 'INSERT', 'UPDATE', 'DELETE']
        ddl_commands = ['CREATE', 'DROP', 'ALTER', 'TRUNCATE']
        tcl_commands = ['COMMIT', 'ROLLBACK']
        connection_commands = ['CONNECT', 'DISCONNECT']
        cursor_commands = ['DECLARE', 'OPEN', 'FETCH', 'CLOSE']
        other_commands = ['INCLUDE', 'BEGIN', 'END', 'CALL', 'MERGE']
        
        def categorize_command(cmd):
            if cmd in dml_commands:
                return 'DML'
            elif cmd in ddl_commands:
                return 'DDL'
            elif cmd in tcl_commands:
                return 'TCL'
            elif cmd in connection_commands:
                return 'Connection'
            elif cmd in cursor_commands:
                return 'Cursor'
            elif cmd in other_commands:
                return 'Other'
            else:
                return 'Other'
        
        # Build command list with percentages
        commands_list = []
        for cmd, count in sorted(command_counts.items(), key=lambda x: x[1], reverse=True):
            percentage = (count / total_commands * 100) if total_commands > 0 else 0
            
            commands_list.append({
                "command": cmd,
                "count": count,
                "percentage": round(percentage, 1),
                "category": categorize_command(cmd)
            })
        
        # Group by category
        categories = defaultdict(list)
        for cmd_info in commands_list:
            categories[cmd_info['category']].append(cmd_info)
        
        return {
            "total_commands": total_commands,
            "unique_command_types": len(command_counts),
            "commands": commands_list,
            "categories": dict(categories)
        }
    
    def get_data_flow_insights(self, project_name: str) -> Dict:
        """
        Get data flow insights (transaction patterns, cursor usage, etc.)
        
        Args:
            project_name: Name of the project
            
        Returns:
            Dictionary containing data flow insights
        """
        # Get table usage and command breakdown
        table_usage = self.get_table_usage_analysis(project_name)
        command_breakdown = self.get_sql_command_breakdown(project_name)
        
        # Categorize tables by access pattern
        read_only_tables = []
        write_only_tables = []
        read_write_tables = []
        
        for table in table_usage['tables']:
            if table['access_pattern'] == 'read-only':
                read_only_tables.append(table['table_name'])
            elif table['access_pattern'] == 'write-only':
                write_only_tables.append(table['table_name'])
            elif table['access_pattern'] == 'read-write':
                read_write_tables.append(table['table_name'])
        
        # Check for transaction management
        command_dict = {cmd['command']: cmd['count'] for cmd in command_breakdown['commands']}
        has_commit = command_dict.get('COMMIT', 0) > 0
        has_rollback = command_dict.get('ROLLBACK', 0) > 0
        
        # Check for cursor usage
        cursor_usage = {
            'DECLARE': command_dict.get('DECLARE', 0),
            'OPEN': command_dict.get('OPEN', 0),
            'FETCH': command_dict.get('FETCH', 0),
            'CLOSE': command_dict.get('CLOSE', 0)
        }
        has_cursors = any(count > 0 for count in cursor_usage.values())
        
        return {
            "read_only_tables": read_only_tables,
            "write_only_tables": write_only_tables,
            "read_write_tables": read_write_tables,
            "transaction_management": {
                "has_commit": has_commit,
                "commit_count": command_dict.get('COMMIT', 0),
                "has_rollback": has_rollback,
                "rollback_count": command_dict.get('ROLLBACK', 0),
                "uses_explicit_transactions": has_commit or has_rollback
            },
            "cursor_usage": {
                "has_cursors": has_cursors,
                "counts": cursor_usage
            },
            "connection_management": {
                "connect_count": command_dict.get('CONNECT', 0),
                "disconnect_count": command_dict.get('DISCONNECT', 0)
            }
        }
