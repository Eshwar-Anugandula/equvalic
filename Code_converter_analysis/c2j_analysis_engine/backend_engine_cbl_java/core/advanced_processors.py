"""
Advanced COBOL Features Processors

Base processor interfaces and implementations for:
1. CICS command processing
2. SQL statement processing  
3. REDEFINES structure processing

These processors extend the IR conversion pipeline to handle enterprise COBOL constructs.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
import re

from .advanced_ir_models import (
    # CICS models
    CicsCommand, CicsCommandType, CicsParameter, CicsResourceType,
    TransactionBoundary, ProgramLink, TerminalIO, CicsIR,
    
    # SQL models
    SqlStatement, SqlStatementType, HostVariable, HostVariableUsage,
    CursorDefinition, TransactionBlock, ErrorHandling, SqlIR,
    
    # REDEFINES models
    RedefinesGroup, RedefinedField, MemoryLayout, UnionType,
    AccessPattern, UnionAccessType, RedefinesIR,
    
    # Enhanced program model
    EnhancedIRProgram
)
from ir_schema.models import IRFieldType
from utils.system_logging import SystemLogger

logger = SystemLogger("core.advanced_processors")


# =============================================================================
# BASE PROCESSOR INTERFACE
# =============================================================================

class AdvancedFeatureProcessor(ABC):
    """Base interface for advanced feature processors"""
    
    def __init__(self):
        self.errors: List[Dict[str, Any]] = []
        self.warnings: List[Dict[str, Any]] = []
    
    @abstractmethod
    def can_process(self, ast_node: Dict[str, Any]) -> bool:
        """Check if this processor can handle the given AST node"""
        pass
    
    @abstractmethod
    def process(self, ast_node: Dict[str, Any]) -> Any:
        """Process the AST node and return IR representation"""
        pass
    
    def add_error(self, message: str, node: Dict[str, Any] = None, **kwargs):
        """Add an error to the processor"""
        error = {
            "message": message,
            "line_number": node.get("startLine") if node else None,
            **kwargs
        }
        self.errors.append(error)
        logger.error(f"Processor error: {message}")
    
    def add_warning(self, message: str, node: Dict[str, Any] = None, **kwargs):
        """Add a warning to the processor"""
        warning = {
            "message": message,
            "line_number": node.get("startLine") if node else None,
            **kwargs
        }
        self.warnings.append(warning)
        logger.warning(f"Processor warning: {message}")


# =============================================================================
# CICS PROCESSOR
# =============================================================================

class CicsProcessor(AdvancedFeatureProcessor):
    """Processes EXEC CICS commands and generates CICS IR"""
    
    def __init__(self):
        super().__init__()
        self.cics_commands: List[CicsCommand] = []
        self.transaction_boundaries: List[TransactionBoundary] = []
        self.program_links: List[ProgramLink] = []
        self.terminal_io: List[TerminalIO] = []
    
    def can_process(self, ast_node: Dict[str, Any]) -> bool:
        """Check if node is an EXEC CICS statement"""
        node_type = ast_node.get("type", "").lower()
        if node_type in ["execstatement", "exec_statement"]:
            # Check if it's a CICS statement
            text = self._safe_get_text(ast_node).upper()
            return "EXEC CICS" in text or "EXEC-CICS" in text
        return False
    
    def process(self, ast_node: Dict[str, Any]) -> CicsCommand:
        """Process EXEC CICS statement and return CicsCommand"""
        try:
            cics_text = self._safe_get_text(ast_node).upper()
            
            # Extract command type
            command_type = self._extract_command_type(cics_text)
            if not command_type:
                self.add_error("Could not determine CICS command type", ast_node)
                return None
            
            # Create CICS command
            command = CicsCommand(
                command_type=command_type,
                line_number=ast_node.get("startLine")
            )
            
            # Extract parameters
            command.parameters = self._extract_parameters(cics_text, command_type)
            
            # Extract resource information
            command.resource_name, command.resource_type = self._extract_resource_info(
                cics_text, command_type
            )
            
            # Extract error handling
            command.resp_field = self._extract_resp_field(cics_text)
            command.resp2_field = self._extract_resp2_field(cics_text)
            command.conditions = self._extract_conditions(cics_text)
            command.handle_conditions = self._extract_handle_conditions(cics_text)
            
            self.cics_commands.append(command)
            return command
            
        except Exception as e:
            self.add_error(f"Error processing CICS command: {str(e)}", ast_node)
            return None
    
    def _extract_command_type(self, cics_text: str) -> Optional[CicsCommandType]:
        """Extract CICS command type from text"""
        # Remove EXEC CICS prefix
        text = re.sub(r"EXEC\s+CICS\s+", "", cics_text).strip()
        
        # Extract first word as command (handle multi-word commands)
        words = text.split()
        if not words:
            return None
        
        command_word = words[0]
        
        # Check for multi-word commands
        if command_word == "HANDLE" and len(words) > 1:
            if words[1] == "CONDITION":
                return CicsCommandType.HANDLE_CONDITION
            elif words[1] == "ABEND":
                return CicsCommandType.HANDLE_ABEND
        
        # Map to enum
        try:
            return CicsCommandType(command_word)
        except ValueError:
            # Try common variations
            command_map = {
                "READNEXT": CicsCommandType.READNEXT,
                "READPREV": CicsCommandType.READPREV,
                "RESETBR": CicsCommandType.RESETBR,
                "ENDBR": CicsCommandType.ENDBR,
                "GETMAIN": CicsCommandType.GETMAIN,
                "FREEMAIN": CicsCommandType.FREEMAIN,
            }
            return command_map.get(command_word)
    
    def _extract_parameters(self, cics_text: str, command_type: CicsCommandType) -> List[CicsParameter]:
        """Extract parameters from CICS command"""
        parameters = []
        
        # Common parameter patterns
        param_patterns = [
            r"INTO\s*\(\s*([^)]+)\s*\)",
            r"FROM\s*\(\s*([^)]+)\s*\)",
            r"LENGTH\s*\(\s*([^)]+)\s*\)",
            r"DATASET\s*\(\s*([^)]+)\s*\)",
            r"FILE\s*\(\s*([^)]+)\s*\)",
            r"PROGRAM\s*\(\s*([^)]+)\s*\)",
            r"COMMAREA\s*\(\s*([^)]+)\s*\)",
            r"MAPSET\s*\(\s*([^)]+)\s*\)",
            r"MAP\s*\(\s*([^)]+)\s*\)",
        ]
        
        for pattern in param_patterns:
            matches = re.finditer(pattern, cics_text)
            for match in matches:
                param_name = pattern.split(r"\s*\(")[0].replace("\\", "")
                param_value = match.group(1).strip()
                
                # Strip quotes from literal values
                param_value = param_value.strip("'\"")
                
                parameters.append(CicsParameter(
                    name=param_name,
                    value=param_value
                ))
        
        return parameters
    
    def _extract_resource_info(self, cics_text: str, command_type: CicsCommandType) -> Tuple[Optional[str], Optional[CicsResourceType]]:
        """Extract resource name and type from CICS command"""
        resource_name = None
        resource_type = None
        
        # Determine resource type based on command
        if command_type in [CicsCommandType.READ, CicsCommandType.WRITE, 
                           CicsCommandType.REWRITE, CicsCommandType.DELETE]:
            # File operations
            file_match = re.search(r"FILE\s*\(\s*([^)]+)\s*\)", cics_text)
            dataset_match = re.search(r"DATASET\s*\(\s*([^)]+)\s*\)", cics_text)
            
            if file_match:
                resource_name = file_match.group(1).strip().strip("'\"")
                resource_type = CicsResourceType.FILE
            elif dataset_match:
                resource_name = dataset_match.group(1).strip().strip("'\"")
                resource_type = CicsResourceType.DATASET
        
        elif command_type in [CicsCommandType.LINK, CicsCommandType.XCTL]:
            # Program operations
            prog_match = re.search(r"PROGRAM\s*\(\s*([^)]+)\s*\)", cics_text)
            if prog_match:
                resource_name = prog_match.group(1).strip().strip("'\"")
                resource_type = CicsResourceType.PROGRAM
        
        elif command_type in [CicsCommandType.SEND, CicsCommandType.RECEIVE]:
            # Terminal operations
            map_match = re.search(r"MAP\s*\(\s*([^)]+)\s*\)", cics_text)
            if map_match:
                resource_name = map_match.group(1).strip().strip("'\"")
                resource_type = CicsResourceType.MAPSET
        
        return resource_name, resource_type
    
    def _extract_resp_field(self, cics_text: str) -> Optional[str]:
        """Extract RESP field from CICS command"""
        resp_match = re.search(r"RESP\s*\(\s*([^)]+)\s*\)", cics_text)
        return resp_match.group(1).strip() if resp_match else None
    
    def _extract_resp2_field(self, cics_text: str) -> Optional[str]:
        """Extract RESP2 field from CICS command"""
        resp2_match = re.search(r"RESP2\s*\(\s*([^)]+)\s*\)", cics_text)
        return resp2_match.group(1).strip() if resp2_match else None
    
    def _extract_conditions(self, cics_text: str) -> List[str]:
        """Extract condition handling from CICS command"""
        conditions = []
        
        condition_patterns = [
            "NOHANDLE",
            "NORESP",
            "ANYKEY",
            "ERASE",
            "ERASEAUP"
        ]
        
        for condition in condition_patterns:
            if condition in cics_text:
                conditions.append(condition)
        
        return conditions
    
    def _extract_handle_conditions(self, cics_text: str) -> Dict[str, str]:
        """
        Extract HANDLE CONDITION mappings for control flow analysis.
        
        HANDLE CONDITION acts like a global try/catch with GOTO behavior.
        Example: HANDLE CONDITION ERROR(ERR-RTN) MAPFAIL(MAP-FAIL-RTN)
        
        Returns:
            Dict mapping condition names to paragraph labels
        """
        handle_conditions = {}
        
        # Common CICS conditions
        known_conditions = [
            'ERROR', 'MAPFAIL', 'NOTFND', 'LENGERR', 'DUPREC', 
            'DUPKEY', 'INVREQ', 'IOERR', 'NOSPACE', 'NOTOPEN',
            'ENDFILE', 'ILLOGIC', 'DISABLED', 'NOTAUTH'
        ]
        
        for condition in known_conditions:
            # Pattern: CONDITION(PARAGRAPH-NAME)
            pattern = rf"{condition}\s*\(\s*([A-Z0-9\-]+)\s*\)"
            match = re.search(pattern, cics_text, re.IGNORECASE)
            if match:
                paragraph_name = match.group(1)
                handle_conditions[condition] = paragraph_name
        
        return handle_conditions
    
    def _safe_get_text(self, node: Dict[str, Any]) -> str:
        """Safely extract text from AST node"""
        if not node:
            return ""
        if "text" in node:
            return node["text"].strip()
        
        # Recursively extract text from children
        texts = []
        for child in node.get("children", []):
            texts.append(self._safe_get_text(child))
        return " ".join(filter(None, texts))
    
    def generate_cics_ir(self) -> CicsIR:
        """Generate complete CICS IR from processed commands"""
        # Analyze transaction boundaries
        self._analyze_transaction_boundaries()
        
        # Analyze program links
        self._analyze_program_links()
        
        # Analyze terminal I/O
        self._analyze_terminal_io()
        
        # Generate summary information
        files_accessed = []
        programs_called = []
        maps_used = []
        
        for command in self.cics_commands:
            if command.resource_type == CicsResourceType.FILE and command.resource_name:
                if command.resource_name not in files_accessed:
                    files_accessed.append(command.resource_name)
            elif command.resource_type == CicsResourceType.PROGRAM and command.resource_name:
                if command.resource_name not in programs_called:
                    programs_called.append(command.resource_name)
            elif command.resource_type == CicsResourceType.MAPSET and command.resource_name:
                if command.resource_name not in maps_used:
                    maps_used.append(command.resource_name)
        
        return CicsIR(
            commands=self.cics_commands,
            transaction_boundaries=self.transaction_boundaries,
            program_links=self.program_links,
            terminal_io=self.terminal_io,
            files_accessed=files_accessed,
            programs_called=programs_called,
            maps_used=maps_used
        )
    
    def _analyze_transaction_boundaries(self):
        """Analyze CICS commands to identify transaction boundaries"""
        current_boundary = None
        
        for command in self.cics_commands:
            if command.command_type in [CicsCommandType.SYNCPOINT, CicsCommandType.ROLLBACK]:
                if current_boundary:
                    if command.command_type == CicsCommandType.SYNCPOINT:
                        current_boundary.syncpoint_commands.append(command)
                    else:
                        current_boundary.rollback_commands.append(command)
                        current_boundary.end_command = command
                        self.transaction_boundaries.append(current_boundary)
                        current_boundary = None
            elif command.command_type == CicsCommandType.RETURN:
                if current_boundary:
                    current_boundary.end_command = command
                    self.transaction_boundaries.append(current_boundary)
                    current_boundary = None
            elif not current_boundary and command.command_type in [
                CicsCommandType.READ, CicsCommandType.WRITE, CicsCommandType.SEND, CicsCommandType.RECEIVE
            ]:
                # Start new transaction boundary
                current_boundary = TransactionBoundary(start_command=command)
        
        # Close any remaining boundary
        if current_boundary:
            self.transaction_boundaries.append(current_boundary)
    
    def _analyze_program_links(self):
        """Analyze CICS program linkage commands"""
        for command in self.cics_commands:
            if command.command_type in [CicsCommandType.LINK, CicsCommandType.XCTL, CicsCommandType.START]:
                if command.resource_name:
                    # Extract COMMAREA information
                    commarea_field = None
                    commarea_length = None
                    
                    for param in command.parameters:
                        if param.name == "COMMAREA":
                            commarea_field = param.value
                        elif param.name == "LENGTH":
                            try:
                                commarea_length = int(param.value)
                            except ValueError:
                                pass
                    
                    link = ProgramLink(
                        source_program="CURRENT",  # Will be set by caller
                        target_program=command.resource_name,
                        link_type=command.command_type.value,
                        commarea_field=commarea_field,
                        commarea_length=commarea_length
                    )
                    self.program_links.append(link)
    
    def _analyze_terminal_io(self):
        """Analyze CICS terminal I/O operations"""
        for command in self.cics_commands:
            if command.command_type in [CicsCommandType.SEND, CicsCommandType.RECEIVE]:
                # Extract terminal I/O information
                map_name = None
                mapset_name = None
                from_field = None
                into_field = None
                
                for param in command.parameters:
                    if param.name == "MAP":
                        map_name = param.value
                    elif param.name == "MAPSET":
                        mapset_name = param.value
                    elif param.name == "FROM":
                        from_field = param.value
                    elif param.name == "INTO":
                        into_field = param.value
                
                terminal_io = TerminalIO(
                    operation_type=command.command_type.value,
                    map_name=map_name,
                    mapset_name=mapset_name,
                    from_field=from_field,
                    into_field=into_field
                )
                self.terminal_io.append(terminal_io)


# =============================================================================
# SQL PROCESSOR
# =============================================================================

class SqlProcessor(AdvancedFeatureProcessor):
    """Processes EXEC SQL statements and generates SQL IR"""
    
    def __init__(self):
        super().__init__()
        self.sql_statements: List[SqlStatement] = []
        self.cursors: List[CursorDefinition] = []
        self.host_variables: List[HostVariable] = []
    
    def can_process(self, ast_node: Dict[str, Any]) -> bool:
        """Check if node is an EXEC SQL statement"""
        node_type = ast_node.get("type", "").lower()
        if node_type in ["execstatement", "exec_statement"]:
            # Check if it's a SQL statement
            text = self._safe_get_text(ast_node).upper()
            return "EXEC SQL" in text or "EXEC-SQL" in text
        return False
    
    def process(self, ast_node: Dict[str, Any]) -> SqlStatement:
        """Process EXEC SQL statement and return SqlStatement"""
        try:
            sql_text = self._safe_get_text(ast_node)
            
            # Clean up SQL text
            clean_sql = self._clean_sql_text(sql_text)
            
            # Extract SQL statement type
            sql_type = self._extract_sql_type(clean_sql)
            if not sql_type:
                self.add_error("Could not determine SQL statement type", ast_node)
                return None
            
            # Create SQL statement
            statement = SqlStatement(
                sql_type=sql_type,
                sql_text=clean_sql,
                line_number=ast_node.get("startLine")
            )
            
            # Extract host variables
            statement.host_variables = self._extract_host_variables(clean_sql)
            
            # Extract cursor information
            if sql_type == SqlStatementType.DECLARE_CURSOR:
                statement.cursor_name = self._extract_cursor_name(clean_sql)
            elif sql_type == SqlStatementType.FETCH:
                statement.cursor_name = self._extract_fetch_cursor_name(clean_sql)
            elif sql_type == SqlStatementType.OPEN_CURSOR:
                statement.cursor_name = self._extract_open_cursor_name(clean_sql)
            elif sql_type == SqlStatementType.CLOSE_CURSOR:
                statement.cursor_name = self._extract_close_cursor_name(clean_sql)
            
            # REQ-04: Extract dynamic SQL information
            elif sql_type == SqlStatementType.EXECUTE_IMMEDIATE:
                source_var = self._extract_dynamic_sql_variable(clean_sql, "EXECUTE_IMMEDIATE")
                statement.metadata['dynamic_sql'] = {
                    'operation': 'EXECUTE_IMMEDIATE',
                    'source_variable': source_var,
                    'requires_lineage': True,
                    'target_tables': ['UNKNOWN']
                }
            elif sql_type == SqlStatementType.PREPARE:
                source_var = self._extract_dynamic_sql_variable(clean_sql, "PREPARE")
                stmt_name = self._extract_prepare_statement_name(clean_sql)
                statement.metadata['dynamic_sql'] = {
                    'operation': 'PREPARE',
                    'source_variable': source_var,
                    'statement_name': stmt_name,
                    'requires_lineage': True,
                    'target_tables': ['UNKNOWN']
                }
            
            # Extract error handling fields
            statement.sqlcode_field = self._extract_sqlcode_field(sql_text)
            statement.sqlstate_field = self._extract_sqlstate_field(sql_text)
            
            self.sql_statements.append(statement)
            return statement
            
        except Exception as e:
            self.add_error(f"Error processing SQL statement: {str(e)}", ast_node)
            return None
    
    def _clean_sql_text(self, sql_text: str) -> str:
        """Clean and normalize SQL text"""
        # Remove EXEC SQL and END-EXEC
        clean = re.sub(r"EXEC\s+SQL\s+", "", sql_text, flags=re.IGNORECASE)
        clean = re.sub(r"END-EXEC", "", clean, flags=re.IGNORECASE)
        
        # NOTE: SQL line comments (--) are now stripped upstream in cobol_preprocessor.py
        # where line boundaries still exist. Stripping here is dangerous (see manager feedback).
        
        # Normalize whitespace
        clean = re.sub(r"\s+", " ", clean).strip()
        
        return clean
    
    def _extract_sql_type(self, sql_text: str) -> Optional[SqlStatementType]:
        """Extract SQL statement type"""
        sql_upper = sql_text.upper().strip()
        
        # REQ-04: Check for dynamic SQL patterns first (multi-word keywords)
        if sql_upper.startswith("EXECUTE IMMEDIATE") or sql_upper.startswith("EXECUTE  IMMEDIATE"):
            return SqlStatementType.EXECUTE_IMMEDIATE
        if sql_upper.startswith("PREPARE "):
            return SqlStatementType.PREPARE
        
        # Map first word to statement type
        first_word = sql_upper.split()[0] if sql_upper.split() else ""
        
        type_map = {
            "SELECT": SqlStatementType.SELECT,
            "INSERT": SqlStatementType.INSERT,
            "UPDATE": SqlStatementType.UPDATE,
            "DELETE": SqlStatementType.DELETE,
            "DECLARE": SqlStatementType.DECLARE_CURSOR,
            "OPEN": SqlStatementType.OPEN_CURSOR,
            "FETCH": SqlStatementType.FETCH,
            "CLOSE": SqlStatementType.CLOSE_CURSOR,
            "COMMIT": SqlStatementType.COMMIT,
            "ROLLBACK": SqlStatementType.ROLLBACK,
            "INCLUDE": SqlStatementType.INCLUDE,
            "WHENEVER": SqlStatementType.WHENEVER,
            "EXECUTE": SqlStatementType.EXECUTE_IMMEDIATE,  # Fallback for EXECUTE
        }
        
        return type_map.get(first_word)
    
    def _extract_host_variables(self, sql_text: str) -> List[HostVariable]:
        """Extract host variables from SQL text"""
        host_vars = []
        
        # Pattern for host variables: :variable-name
        host_var_pattern = r":([A-Za-z][A-Za-z0-9\-_]*)"
        
        matches = re.finditer(host_var_pattern, sql_text)
        for match in matches:
            var_name = match.group(1)
            
            # Determine usage based on context
            usage = self._determine_host_variable_usage(sql_text, var_name)
            
            # Check for indicator variable
            indicator_var = self._find_indicator_variable(sql_text, var_name)
            
            host_var = HostVariable(
                cobol_name=var_name,
                usage=usage,
                indicator_variable=indicator_var
            )
            
            host_vars.append(host_var)
        
        return host_vars
    
    def _determine_host_variable_usage(self, sql_text: str, var_name: str) -> HostVariableUsage:
        """Determine how a host variable is used in SQL"""
        sql_upper = sql_text.upper()
        var_pattern = f":{var_name.upper()}"
        
        # Check context around the variable
        var_pos = sql_upper.find(var_pattern)
        if var_pos == -1:
            return HostVariableUsage.INPUT
        
        # Look at surrounding context
        before_text = sql_upper[:var_pos].strip()
        after_text = sql_upper[var_pos + len(var_pattern):].strip()
        
        # INTO clause indicates output
        if "INTO" in before_text[-20:]:
            return HostVariableUsage.OUTPUT
        
        # WHERE, SET, VALUES clauses typically indicate input
        if any(keyword in before_text[-20:] for keyword in ["WHERE", "SET", "VALUES", "="]):
            return HostVariableUsage.INPUT
        
        # Default to input
        return HostVariableUsage.INPUT
    
    def _find_indicator_variable(self, sql_text: str, var_name: str) -> Optional[str]:
        """Find indicator variable for a host variable"""
        # Pattern: :var-name :indicator-var
        pattern = f":{var_name}\\s+:([A-Za-z][A-Za-z0-9\\-_]*)"
        match = re.search(pattern, sql_text, re.IGNORECASE)
        return match.group(1) if match else None
    
    def _extract_cursor_name(self, sql_text: str) -> Optional[str]:
        """Extract cursor name from DECLARE CURSOR statement"""
        # Pattern: DECLARE cursor-name CURSOR
        pattern = r"DECLARE\s+([A-Za-z][A-Za-z0-9\-_]*)\s+CURSOR"
        match = re.search(pattern, sql_text, re.IGNORECASE)
        return match.group(1) if match else None
    
    def _extract_fetch_cursor_name(self, sql_text: str) -> Optional[str]:
        """Extract cursor name from FETCH statement"""
        # Pattern: FETCH cursor-name
        pattern = r"FETCH\s+([A-Za-z][A-Za-z0-9\-_]*)"
        match = re.search(pattern, sql_text, re.IGNORECASE)
        return match.group(1) if match else None
    
    def _extract_open_cursor_name(self, sql_text: str) -> Optional[str]:
        """Extract cursor name from OPEN statement"""
        # Pattern: OPEN cursor-name
        pattern = r"OPEN\s+([A-Za-z][A-Za-z0-9\-_]*)"
        match = re.search(pattern, sql_text, re.IGNORECASE)
        return match.group(1) if match else None
    
    def _extract_close_cursor_name(self, sql_text: str) -> Optional[str]:
        """Extract cursor name from CLOSE statement"""
        # Pattern: CLOSE cursor-name
        pattern = r"CLOSE\s+([A-Za-z][A-Za-z0-9\-_]*)"
        match = re.search(pattern, sql_text, re.IGNORECASE)
        return match.group(1) if match else None
    
    def _extract_dynamic_sql_variable(self, sql_text: str, operation: str) -> Optional[str]:
        """
        REQ-04: Extract source variable from dynamic SQL statement
        
        Examples:
            EXECUTE IMMEDIATE :WS-QUERY → WS-QUERY
            PREPARE STMT1 FROM :WS-SQL → WS-SQL
        """
        if operation == "EXECUTE_IMMEDIATE":
            # Pattern: EXECUTE IMMEDIATE :variable-name
            pattern = r"EXECUTE\s+IMMEDIATE\s+:([A-Za-z][A-Za-z0-9\-_]*)"
            match = re.search(pattern, sql_text, re.IGNORECASE)
            return match.group(1) if match else None
        elif operation == "PREPARE":
            # Pattern: PREPARE stmt FROM :variable-name
            pattern = r"PREPARE\s+\w+\s+FROM\s+:([A-Za-z][A-Za-z0-9\-_]*)"
            match = re.search(pattern, sql_text, re.IGNORECASE)
            return match.group(1) if match else None
        return None
    
    def _extract_prepare_statement_name(self, sql_text: str) -> Optional[str]:
        """
        REQ-04: Extract statement name from PREPARE statement
        
        Example:
            PREPARE STMT1 FROM :WS-SQL → STMT1
        """
        # Pattern: PREPARE statement-name FROM
        pattern = r"PREPARE\s+([A-Za-z][A-Za-z0-9\-_]*)\s+FROM"
        match = re.search(pattern, sql_text, re.IGNORECASE)
        return match.group(1) if match else None
    
    def _extract_sqlcode_field(self, sql_text: str) -> Optional[str]:
        """Extract SQLCODE field reference"""
        # Look for SQLCODE references in surrounding COBOL code
        # This would need to be enhanced to look at broader context
        return None
    
    def _extract_sqlstate_field(self, sql_text: str) -> Optional[str]:
        """Extract SQLSTATE field reference"""
        # Look for SQLSTATE references in surrounding COBOL code
        # This would need to be enhanced to look at broader context
        return None
    
    def _safe_get_text(self, node: Dict[str, Any]) -> str:
        """Safely extract text from AST node"""
        if not node:
            return ""
        if "text" in node:
            return node["text"].strip()
        
        # Recursively extract text from children
        texts = []
        for child in node.get("children", []):
            texts.append(self._safe_get_text(child))
        return " ".join(filter(None, texts))
    
    def generate_sql_ir(self) -> SqlIR:
        """Generate complete SQL IR from processed statements"""
        # Group statements into transactions
        transactions = self._analyze_transactions()
        
        # Analyze cursors
        cursors = self._analyze_cursors()
        
        # Collect all unique host variables
        all_host_vars = []
        seen_vars = set()
        
        for stmt in self.sql_statements:
            for hv in stmt.host_variables:
                if hv.cobol_name not in seen_vars:
                    all_host_vars.append(hv)
                    seen_vars.add(hv.cobol_name)
        
        # REQ-05: Validate cursor lifecycle
        cursor_errors = self.validate_cursor_lifecycle()
        
        sql_ir = SqlIR(
            statements=self.sql_statements,
            cursors=cursors,
            transactions=transactions,
            all_host_variables=all_host_vars
        )
        
        # Add validation errors to metadata
        if cursor_errors:
            sql_ir.metadata['cursor_validation_errors'] = cursor_errors
        
        return sql_ir
    
    def _analyze_transactions(self) -> List[TransactionBlock]:
        """Analyze SQL statements to identify transaction blocks"""
        transactions = []
        current_block = None
        
        for stmt in self.sql_statements:
            if stmt.sql_type in [SqlStatementType.INSERT, SqlStatementType.UPDATE, SqlStatementType.DELETE]:
                if not current_block:
                    current_block = TransactionBlock()
                current_block.statements.append(stmt)
            elif stmt.sql_type == SqlStatementType.COMMIT:
                if current_block:
                    current_block.commit_statement = stmt
                    transactions.append(current_block)
                    current_block = None
            elif stmt.sql_type == SqlStatementType.ROLLBACK:
                if current_block:
                    current_block.rollback_statement = stmt
                    transactions.append(current_block)
                    current_block = None
        
        # Close any remaining block
        if current_block:
            transactions.append(current_block)
        
        return transactions
    
    def _analyze_cursors(self) -> List[CursorDefinition]:
        """Analyze cursor declarations and usage"""
        cursors = []
        cursor_map = {}
        
        # Find DECLARE CURSOR statements
        for stmt in self.sql_statements:
            if stmt.sql_type == SqlStatementType.DECLARE_CURSOR and stmt.cursor_name:
                cursor_def = CursorDefinition(
                    cursor_name=stmt.cursor_name,
                    select_statement=stmt
                )
                cursors.append(cursor_def)
                cursor_map[stmt.cursor_name] = cursor_def
        
        return cursors
    
    def validate_cursor_lifecycle(self) -> List[Dict[str, Any]]:
        """
        REQ-05: Validate cursor lifecycle rules
        Ensures: DECLARE → OPEN → FETCH → CLOSE ordering
        """
        from .advanced_ir_models import CursorLifecycle, CursorValidationError
        
        cursor_lifecycles: Dict[str, CursorLifecycle] = {}
        errors: List[Dict[str, Any]] = []
        
        for stmt in self.sql_statements:
            cursor_name = stmt.cursor_name
            if not cursor_name:
                continue
            
            # Initialize lifecycle tracker if not exists
            if cursor_name not in cursor_lifecycles:
                cursor_lifecycles[cursor_name] = CursorLifecycle(cursor_name=cursor_name)
            
            lifecycle = cursor_lifecycles[cursor_name]
            line = stmt.line_number
            
            if stmt.sql_type == SqlStatementType.DECLARE_CURSOR:
                if lifecycle.declared_at is not None:
                    errors.append({
                        'cursor_name': cursor_name,
                        'error_type': 'DUPLICATE_DECLARE',
                        'message': f"Cursor {cursor_name} declared multiple times",
                        'line_number': line,
                        'severity': 'WARNING'
                    })
                lifecycle.declared_at = line
                
            elif stmt.sql_type == SqlStatementType.OPEN_CURSOR:
                if lifecycle.declared_at is None:
                    errors.append({
                        'cursor_name': cursor_name,
                        'error_type': 'OPEN_BEFORE_DECLARE',
                        'message': f"OPEN {cursor_name} at line {line} before DECLARE",
                        'line_number': line,
                        'severity': 'ERROR'
                    })
                    lifecycle.is_valid = False
                lifecycle.opened_at.append(line)
                
            elif stmt.sql_type == SqlStatementType.FETCH:
                if lifecycle.declared_at is None:
                    errors.append({
                        'cursor_name': cursor_name,
                        'error_type': 'FETCH_BEFORE_DECLARE',
                        'message': f"FETCH {cursor_name} at line {line} before DECLARE",
                        'line_number': line,
                        'severity': 'ERROR'
                    })
                    lifecycle.is_valid = False
                elif not lifecycle.opened_at:
                    errors.append({
                        'cursor_name': cursor_name,
                        'error_type': 'FETCH_BEFORE_OPEN',
                        'message': f"FETCH {cursor_name} at line {line} before OPEN",
                        'line_number': line,
                        'severity': 'WARNING'
                    })
                lifecycle.fetched_at.append(line)
                
            elif stmt.sql_type == SqlStatementType.CLOSE_CURSOR:
                if lifecycle.declared_at is None:
                    errors.append({
                        'cursor_name': cursor_name,
                        'error_type': 'CLOSE_BEFORE_DECLARE',
                        'message': f"CLOSE {cursor_name} at line {line} before DECLARE",
                        'line_number': line,
                        'severity': 'ERROR'
                    })
                    lifecycle.is_valid = False
                lifecycle.closed_at.append(line)
        
        # Check for unclosed cursors
        for cursor_name, lifecycle in cursor_lifecycles.items():
            if lifecycle.opened_at and not lifecycle.closed_at:
                errors.append({
                    'cursor_name': cursor_name,
                    'error_type': 'CURSOR_NOT_CLOSED',
                    'message': f"Cursor {cursor_name} opened but never closed",
                    'line_number': lifecycle.opened_at[0],
                    'severity': 'WARNING'
                })
        
        return errors


# =============================================================================
# REDEFINES PROCESSOR
# =============================================================================

class RedefinesProcessor(AdvancedFeatureProcessor):
    """Processes REDEFINES clauses and generates REDEFINES IR"""
    
    def __init__(self):
        super().__init__()
        self.redefines_groups: List[RedefinesGroup] = []
        self.memory_layouts: Dict[str, MemoryLayout] = {}
    
    def can_process(self, ast_node: Dict[str, Any]) -> bool:
        """Check if node contains REDEFINES clause"""
        node_type = ast_node.get("type", "").lower()
        if node_type in ["datadescriptionentry", "data_description_entry"]:
            text = self._safe_get_text(ast_node).upper()
            return "REDEFINES" in text
        return False
    
    def process(self, ast_node: Dict[str, Any]) -> RedefinesGroup:
        """Process REDEFINES clause and return RedefinesGroup"""
        try:
            # Extract field information
            field_name = self._extract_field_name(ast_node)
            redefines_target = self._extract_redefines_target(ast_node)
            level = self._extract_level_number(ast_node)
            
            if not field_name or not redefines_target:
                self.add_error("Could not extract REDEFINES information", ast_node)
                return None
            
            # Create redefined field
            redefined_field = RedefinedField(
                name=field_name,
                original_field=redefines_target,
                data_type=self._infer_field_type(ast_node),
                level=level,
                offset=0,  # Will be calculated later
                length=self._calculate_field_length(ast_node),
                pic=self._extract_pic_clause(ast_node)
            )
            
            # Find or create redefines group
            group = self._find_or_create_group(redefines_target)
            group.redefined_fields.append(redefined_field)
            
            return group
            
        except Exception as e:
            self.add_error(f"Error processing REDEFINES: {str(e)}", ast_node)
            return None
    
    def _extract_field_name(self, ast_node: Dict[str, Any]) -> Optional[str]:
        """Extract field name from data description entry"""
        # Look for identifier or word child
        for child in ast_node.get("children", []):
            child_type = child.get("type", "").lower()
            if child_type in ["identifier", "word", "dataname"]:
                return self._safe_get_text(child)
        return None
    
    def _extract_redefines_target(self, ast_node: Dict[str, Any]) -> Optional[str]:
        """Extract the field being redefined"""
        text = self._safe_get_text(ast_node).upper()
        
        # Pattern: REDEFINES target-field
        match = re.search(r"REDEFINES\s+([A-Za-z][A-Za-z0-9\-_]*)", text)
        return match.group(1) if match else None
    
    def _extract_level_number(self, ast_node: Dict[str, Any]) -> int:
        """Extract level number from data description entry"""
        # Look for level number child
        for child in ast_node.get("children", []):
            child_type = child.get("type", "").lower()
            if child_type in ["levelnumber", "level_number", "integer"]:
                text = self._safe_get_text(child)
                try:
                    return int(text)
                except ValueError:
                    pass
        return 1
    
    def _extract_pic_clause(self, ast_node: Dict[str, Any]) -> Optional[str]:
        """Extract PIC clause from data description entry"""
        text = self._safe_get_text(ast_node).upper()
        
        # Pattern: PIC or PICTURE IS
        pic_match = re.search(r"(?:PIC|PICTURE)\s+(?:IS\s+)?([^\s.]+)", text)
        return pic_match.group(1) if pic_match else None
    
    def _infer_field_type(self, ast_node: Dict[str, Any]) -> IRFieldType:
        """Infer field type from PIC clause"""
        pic = self._extract_pic_clause(ast_node)
        if not pic:
            return IRFieldType.UNKNOWN
        
        pic_upper = pic.upper()
        if "X" in pic_upper or "A" in pic_upper:
            return IRFieldType.STRING
        elif "V" in pic_upper or "." in pic_upper:
            return IRFieldType.DECIMAL
        elif "9" in pic_upper:
            return IRFieldType.INTEGER
        else:
            return IRFieldType.UNKNOWN
    
    def _calculate_field_length(self, ast_node: Dict[str, Any]) -> int:
        """Calculate field length from PIC clause"""
        pic = self._extract_pic_clause(ast_node)
        if not pic:
            return 0
        
        # Simple length calculation
        # This should be enhanced for complex PIC clauses
        length = 0
        
        # Count X's and A's
        length += pic.count("X") + pic.count("A")
        
        # Count 9's
        length += pic.count("9")
        
        # Handle repetition: X(10), 9(5)
        repetition_matches = re.finditer(r"[XA9]\((\d+)\)", pic)
        for match in repetition_matches:
            repetitions = int(match.group(1))
            # Subtract 1 because we already counted the base character
            length += repetitions - 1
        
        return max(length, 1)
    
    def _find_or_create_group(self, base_field: str) -> RedefinesGroup:
        """Find existing group or create new one for base field"""
        for group in self.redefines_groups:
            if group.base_field == base_field:
                return group
        
        # Create new group
        group = RedefinesGroup(
            base_field=base_field,
            memory_layout=MemoryLayout(
                base_field=base_field,
                total_length=0  # Will be calculated later
            )
        )
        self.redefines_groups.append(group)
        return group
    
    def _safe_get_text(self, node: Dict[str, Any]) -> str:
        """Safely extract text from AST node"""
        if not node:
            return ""
        if "text" in node:
            return node["text"].strip()
        
        # Recursively extract text from children
        texts = []
        for child in node.get("children", []):
            texts.append(self._safe_get_text(child))
        return " ".join(filter(None, texts))
    
    def generate_redefines_ir(self) -> RedefinesIR:
        """Generate complete REDEFINES IR from processed groups"""
        # Calculate memory layouts
        self._calculate_memory_layouts()
        
        # Generate union type mappings
        type_mappings = self._generate_union_types()
        
        # Analyze access patterns (would need broader context)
        access_patterns = []
        
        # Detect conflicts
        memory_conflicts = self._detect_memory_conflicts()
        
        return RedefinesIR(
            union_groups=self.redefines_groups,
            type_mappings=type_mappings,
            access_patterns=access_patterns,
            memory_conflicts=memory_conflicts
        )
    
    def _calculate_memory_layouts(self):
        """Calculate memory layouts for all REDEFINES groups"""
        for group in self.redefines_groups:
            layout = group.memory_layout
            
            # Calculate total length (max of all redefined fields)
            max_length = 0
            for field in group.redefined_fields:
                max_length = max(max_length, field.length)
            
            layout.total_length = max_length
            
            # Set offsets (all start at 0 for REDEFINES)
            for field in group.redefined_fields:
                field.offset = 0
                layout.memory_map[0] = field.name
            
            layout.overlapping_fields = group.redefined_fields
    
    def _generate_union_types(self) -> Dict[str, UnionType]:
        """Generate union type mappings for REDEFINES groups"""
        type_mappings = {}
        
        for group in self.redefines_groups:
            union_name = f"{group.base_field}Union"
            
            union_type = UnionType(
                union_name=union_name,
                base_field=group.base_field,
                interpretations=group.redefined_fields
            )
            
            type_mappings[group.base_field] = union_type
        
        return type_mappings
    
    def _detect_memory_conflicts(self) -> List[Dict[str, Any]]:
        """Detect memory layout conflicts in REDEFINES groups"""
        conflicts = []
        
        for group in self.redefines_groups:
            # Check for length mismatches
            lengths = [field.length for field in group.redefined_fields]
            if len(set(lengths)) > 1:
                conflicts.append({
                    "type": "length_mismatch",
                    "group": group.base_field,
                    "details": f"Fields have different lengths: {lengths}"
                })
        
        return conflicts


# =============================================================================
# PROCESSOR REGISTRY
# =============================================================================

class AdvancedProcessorRegistry:
    """Registry for managing advanced feature processors"""
    
    def __init__(self):
        self.processors = [
            CicsProcessor(),
            SqlProcessor(),
            RedefinesProcessor()
        ]
    
    def process_node(self, ast_node: Dict[str, Any]) -> List[Any]:
        """Process AST node with all applicable processors"""
        results = []
        
        for processor in self.processors:
            if processor.can_process(ast_node):
                result = processor.process(ast_node)
                if result:
                    results.append(result)
        
        return results
    
    def get_processor(self, processor_type: str) -> Optional[AdvancedFeatureProcessor]:
        """Get processor by type"""
        type_map = {
            "cics": CicsProcessor,
            "sql": SqlProcessor,
            "redefines": RedefinesProcessor
        }
        
        processor_class = type_map.get(processor_type.lower())
        if processor_class:
            for processor in self.processors:
                if isinstance(processor, processor_class):
                    return processor
        
        return None
    
    def generate_enhanced_ir(self, base_program: Any) -> EnhancedIRProgram:
        """Generate enhanced IR program with all advanced features"""
        enhanced = EnhancedIRProgram(base_program=base_program)
        
        # Generate CICS IR
        cics_processor = self.get_processor("cics")
        if cics_processor and cics_processor.cics_commands:
            enhanced.cics_ir = cics_processor.generate_cics_ir()
            enhanced.uses_cics = True
            enhanced.enterprise_patterns.append("CICS")
        
        # Generate SQL IR
        sql_processor = self.get_processor("sql")
        if sql_processor and sql_processor.sql_statements:
            enhanced.sql_ir = sql_processor.generate_sql_ir()
            enhanced.uses_sql = True
            enhanced.enterprise_patterns.append("DB2_SQL")
        
        # Generate REDEFINES IR
        redefines_processor = self.get_processor("redefines")
        if redefines_processor and redefines_processor.redefines_groups:
            enhanced.redefines_ir = redefines_processor.generate_redefines_ir()
            enhanced.uses_complex_redefines = True
            enhanced.enterprise_patterns.append("COMPLEX_REDEFINES")
        
        # Set framework requirements
        if enhanced.uses_cics:
            enhanced.framework_requirements.extend(["Spring Transaction", "JTA"])
        if enhanced.uses_sql:
            enhanced.framework_requirements.extend(["JPA", "Spring Data"])
        if enhanced.uses_complex_redefines:
            enhanced.framework_requirements.extend(["Jackson", "Bean Validation"])
        
        return enhanced