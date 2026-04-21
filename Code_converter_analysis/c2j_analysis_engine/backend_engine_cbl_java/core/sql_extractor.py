"""
SQL Extractor - Extracts SQL statements and CICS commands from preprocessed COBOL
Part of the Analysis Engine
"""
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
from utils.system_logging import SystemLogger

logger = SystemLogger("core.sql_extractor")


@dataclass
class SQLStatement:
    """Represents an extracted SQL statement"""
    line_number: int
    sql_type: str  # CONNECT, SELECT, INSERT, UPDATE, DELETE, etc.
    original_sql: str
    host_variables: List[str]
    tables: List[str]
    columns: List[str]
    indicator_variables: Optional[Dict[str, str]] = None  # Maps data var -> indicator var (for NULL handling)
    
    def to_dict(self):
        """Convert to dictionary"""
        return asdict(self)


class SQLExtractor:
    """Extracts SQL statements from preprocessed COBOL files"""
    
    def __init__(self):
        self.logger = logger
    
    def extract_from_preprocessed(self, preprocessed_file: Path) -> Dict[int, SQLStatement]:
        """
        Extract all SQL statements from preprocessed file
        
        Args:
            preprocessed_file: Path to preprocessed COBOL file
            
        Returns:
            Dictionary mapping line numbers to SQL statements
        """
        if not preprocessed_file.exists():
            self.logger.warning(f"Preprocessed file not found: {preprocessed_file}")
            return {}
        
        self.logger.info(f"Extracting SQL from: {preprocessed_file}")
        
        sql_statements = {}
        
        with open(preprocessed_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        in_sql_block = False
        sql_lines = []
        sql_start_line = None
        block_type = None
        pending_stmt = None
        pending_line = None
        
        for line_num, line in enumerate(lines, 1):
            stripped = line.strip()
            
            # Check for SQL/CICS comment marker
            if '*> [SQL]' in stripped:
                # If a pending single-line statement wasn't paired with a placeholder, finalize it now
                if pending_stmt is not None and not in_sql_block:
                    sql_statements[pending_line] = pending_stmt
                    pending_stmt = None
                    pending_line = None

                if not in_sql_block:
                    in_sql_block = True
                    sql_start_line = line_num
                    sql_lines = []
                    block_type = 'SQL'
                
                # Extract SQL content after marker
                parts = stripped.split(']', 1)
                if len(parts) > 1:
                    sql_content = parts[1].strip()
                    if sql_content:
                        sql_upper = sql_content.upper()
                        # Handle single-line EXEC SQL ... END-EXEC
                        if sql_upper.startswith('EXEC SQL') and 'END-EXEC' in sql_upper:
                            # Extract content between EXEC SQL and END-EXEC
                            start_idx = len('EXEC SQL')
                            end_idx = sql_upper.rfind('END-EXEC')
                            inner = sql_content[start_idx:end_idx].strip()
                            if inner:
                                # Create a pending statement; may be paired with a placeholder
                                pending_stmt = self._parse_sql_statement(inner, line_num, block_type)
                                pending_line = line_num
                                # Single-line statement doesn't need to stay in an open block
                                in_sql_block = False
                        # Skip EXEC SQL/CICS wrapper lines but NOT EXECUTE IMMEDIATE
                        # IMPORTANT: Check for 'EXEC SQL' not just 'EXEC' to allow EXECUTE IMMEDIATE
                        elif not sql_upper.startswith('EXEC SQL') and not sql_upper.startswith('EXEC CICS') and not sql_upper.startswith('END-EXEC'):
                            sql_lines.append(sql_content)
            
            elif '*> [CICS]' in stripped:
                if pending_stmt is not None and not in_sql_block:
                    sql_statements[pending_line] = pending_stmt
                    pending_stmt = None
                    pending_line = None

                if not in_sql_block:
                    in_sql_block = True
                    sql_start_line = line_num
                    sql_lines = []
                    block_type = 'CICS'
                
                parts = stripped.split(']', 1)
                if len(parts) > 1:
                    cics_content = parts[1].strip()
                    if cics_content:
                        cics_upper = cics_content.upper()
                        # Handle single-line EXEC CICS ... END-EXEC
                        if cics_upper.startswith('EXEC CICS') and 'END-EXEC' in cics_upper:
                            start_idx = len('EXEC CICS')
                            end_idx = cics_upper.rfind('END-EXEC')
                            inner = cics_content[start_idx:end_idx].strip()
                            if inner:
                                pending_stmt = self._parse_sql_statement(inner, line_num, block_type)
                                pending_line = line_num
                                in_sql_block = False
                        # Multi-line CICS: first line (EXEC CICS ... without END-EXEC) or continuation
                        elif cics_upper.startswith('EXEC CICS') and 'END-EXEC' not in cics_upper:
                            sql_lines.append(cics_content)
                        elif not cics_upper.startswith('EXEC') and not cics_upper.startswith('END-EXEC'):
                            sql_lines.append(cics_content)
            
            # Check for placeholder (marks end of SQL/CICS block)
            # The preprocessor outputs CONTINUE (or CONTINUE.) after SQL/CICS blocks
            elif ('[SQL-PLACEHOLDER]' in stripped or '[CICS-PLACEHOLDER]' in stripped
                  or (in_sql_block and stripped in ('CONTINUE', 'CONTINUE.'))
                  or (pending_stmt is not None and stripped in ('CONTINUE', 'CONTINUE.'))
                  ):
                # Prefer pairing placeholder with pending single-line statement
                if pending_stmt is not None:
                    sql_statements[line_num] = pending_stmt
                    pending_stmt = None
                    pending_line = None
                    in_sql_block = False
                    sql_lines = []
                    sql_start_line = None
                    block_type = None
                    continue
                if not in_sql_block:
                    continue

                # Process collected SQL/CICS
                if sql_lines:
                    # Strip SQL line comments (-- ...) before joining
                    # These comments go to end-of-line, so when lines are joined
                    # they would comment out subsequent SQL clauses
                    cleaned_lines = []
                    for sql_line in sql_lines:
                        # Remove -- comment and everything after it
                        if '--' in sql_line:
                            sql_line = sql_line.split('--')[0].strip()
                        if sql_line:  # Only add non-empty lines
                            cleaned_lines.append(sql_line)
                    sql_text = ' '.join(cleaned_lines)
                    stmt = self._parse_sql_statement(sql_text, line_num, block_type)
                    if stmt:
                        sql_statements[line_num] = stmt
                        self.logger.debug(f"  Extracted {stmt.sql_type} at line {line_num}")
                
                in_sql_block = False
                sql_lines = []
                sql_start_line = None
                block_type = None
            else:
                # If we hit a non-marker line and have a pending single-line statement, finalize it
                if pending_stmt is not None and not in_sql_block:
                    sql_statements[pending_line] = pending_stmt
                    pending_stmt = None
                    pending_line = None
        
        # Flush any pending single-line statement at EOF
        if pending_stmt is not None:
            sql_statements[pending_line] = pending_stmt

        self.logger.info(f"✓ Extracted {len(sql_statements)} SQL/CICS statements")
        return sql_statements
    
    def _parse_sql_statement(self, sql_text: str, line_num: int, block_type: str = 'SQL') -> Optional[SQLStatement]:
        """Parse SQL statement to extract metadata"""
        
        if not sql_text.strip():
            return None
        
        # Clean COBOL continuation artifacts from SQL text
        sql_text = self._clean_continuation_artifacts(sql_text)
        
        # Determine SQL type
        sql_upper = sql_text.upper().strip()
        sql_type = None

        # Phase A (CICS capture): For CICS blocks, recognize CICS verb FIRST so we don't treat
        # RETURN, ASSIGN, LINK, etc. as SQL. Use first word(s) to set CICS_* type and return
        # immediately without SQL table/host extraction.
        if block_type == 'CICS':
            # Strip "EXEC CICS " prefix so we match the real verb (RETURN, LINK, etc.)
            cics_body = sql_upper
            if cics_body.startswith('EXEC CICS '):
                cics_body = cics_body[10:].strip()
            elif cics_body.startswith('EXEC CICS'):
                cics_body = cics_body[9:].strip()
            # Two-word verbs first
            if cics_body.startswith('HANDLE CONDITION'):
                sql_type = 'CICS_HANDLE_CONDITION'
            elif cics_body.startswith('HANDLE AID'):
                sql_type = 'CICS_HANDLE_AID'
            else:
                # Single-word CICS verbs (match first word of body)
                cics_verbs = [
                    'RETURN', 'ASSIGN', 'LINK', 'XCTL', 'SEND', 'RECEIVE',
                    'READ', 'WRITE', 'REWRITE', 'DELETE', 'STARTBR', 'READNEXT', 'ENDBR',
                    'RELEASE', 'CONVERSE', 'ISSUE', 'POST', 'WAIT', 'SUSPEND',
                    'RESUME', 'FORCE', 'INQUIRE', 'EXTRACT', 'IGNORE', 'ADDRESS',
                    'ABEND', 'DUMP', 'PUSH', 'POP', 'GETMAIN', 'FREEMAIN',
                    'DELAY',  # EXEC CICS DELAY (e.g. DB2RECV)
                ]
                first_word = cics_body.split(None, 1)[0] if cics_body else ''
                for verb in cics_verbs:
                    if first_word == verb:
                        sql_type = f"CICS_{verb}"
                        break
                if not sql_type:
                    sql_type = 'CICS_COMMAND'  # unknown CICS verb still goes to dialects.cics

            return SQLStatement(
                line_number=line_num,
                sql_type=sql_type,
                original_sql=sql_text,
                host_variables=[],
                tables=[],
                columns=[],
                indicator_variables=None
            )

        # SQL keywords (only for block_type != CICS)
        sql_keywords = [
            'SELECT', 'INSERT', 'UPDATE', 'DELETE',
            'CONNECT', 'DISCONNECT', 'COMMIT', 'ROLLBACK',
            'DECLARE', 'OPEN', 'FETCH', 'CLOSE',
            'INCLUDE', 'BEGIN', 'END',
            'EXECUTE'  # For EXECUTE IMMEDIATE dynamic SQL
        ]
        for keyword in sql_keywords:
            if sql_upper.startswith(keyword):
                sql_type = keyword
                break
        if not sql_type:
            sql_type = 'SQL_STATEMENT'

        # Extract host variables (COBOL variables in SQL, prefixed with :)
        # COBOL identifiers can contain letters, numbers, hyphens, and underscores
        # Also detect indicator variables: two :VARs without comma = data + indicator pair
        host_vars, indicator_vars = self._extract_host_variables_with_indicators(sql_text)
        # Remove duplicates while preserving order
        host_vars = list(dict.fromkeys(host_vars))
        
        # Extract table names (enhanced to handle multiple patterns)
        tables = []
        
        # FROM clause - handle comma-separated tables (old-style joins)
        # Pattern: FROM TABLE1, TABLE2, TABLE3
        from_match = re.search(r'FROM\s+([\w\s,\.]+?)(?:\s+WHERE|\s+LEFT|\s+RIGHT|\s+INNER|\s+FULL|\s+CROSS|\s+JOIN|\s+GROUP|\s+ORDER|\s+HAVING|\s+UNION|\s+INTERSECT|\s+EXCEPT|$)', sql_upper)
        if from_match:
            from_clause = from_match.group(1).strip()
            # Split by comma for multiple tables
            for table_ref in from_clause.split(','):
                table_ref = table_ref.strip()
                if table_ref:
                    # Handle schema-qualified names (SCHEMA.TABLE)
                    # Extract the last part after dots
                    parts = table_ref.split('.')
                    table_name = parts[-1].strip()
                    # Remove alias if present (TABLE1 T1 or TABLE1 AS T1)
                    table_name = re.split(r'\s+', table_name)[0]
                    if table_name and table_name not in ['AS', 'ON', 'WHERE']:
                        tables.append(table_name)
        
        # JOIN clauses (INNER JOIN, LEFT JOIN, RIGHT JOIN, FULL JOIN, etc.)
        join_matches = re.finditer(r'(?:INNER\s+|LEFT\s+OUTER\s+|LEFT\s+|RIGHT\s+OUTER\s+|RIGHT\s+|FULL\s+OUTER\s+|FULL\s+|CROSS\s+)?JOIN\s+([\w\.]+)', sql_upper)
        for match in join_matches:
            table_ref = match.group(1).strip()
            # Handle schema-qualified names
            parts = table_ref.split('.')
            table_name = parts[-1].strip()
            if table_name:
                tables.append(table_name)
        
        # INTO clause (INSERT, FETCH)
        if sql_type in ['INSERT', 'FETCH']:
            into_match = re.search(r'INTO\s+([\w\.]+)', sql_upper)
            if into_match:
                table_ref = into_match.group(1).strip()
                parts = table_ref.split('.')
                table_name = parts[-1].strip()
                if table_name:
                    tables.append(table_name)
        
        # For INSERT with SELECT, also extract tables from SELECT portion
        if sql_type == 'INSERT' and 'SELECT' in sql_upper:
            # Find the SELECT portion after INSERT INTO
            select_match = re.search(r'INSERT\s+INTO\s+[\w\.]+.*?SELECT\s+(.*)', sql_upper, re.DOTALL)
            if select_match:
                select_portion = select_match.group(1)
                # Extract FROM tables in SELECT
                select_from_match = re.search(r'FROM\s+([\w\s,\.]+?)(?:\s+WHERE|\s+LEFT|\s+RIGHT|\s+INNER|\s+FULL|\s+CROSS|\s+JOIN|\s+GROUP|\s+ORDER|\s+HAVING|$)', select_portion)
                if select_from_match:
                    from_clause = select_from_match.group(1).strip()
                    for table_ref in from_clause.split(','):
                        table_ref = table_ref.strip()
                        if table_ref:
                            parts = table_ref.split('.')
                            table_name = parts[-1].strip()
                            table_name = re.split(r'\s+', table_name)[0]
                            if table_name and table_name not in ['AS', 'ON', 'WHERE']:
                                tables.append(table_name)
        
        # UPDATE clause
        if sql_type == 'UPDATE':
            update_match = re.search(r'UPDATE\s+([\w\.]+)', sql_upper)
            if update_match:
                table_ref = update_match.group(1).strip()
                parts = table_ref.split('.')
                table_name = parts[-1].strip()
                if table_name:
                    tables.append(table_name)
        
        # DELETE FROM clause
        if sql_type == 'DELETE':
            delete_match = re.search(r'DELETE\s+FROM\s+([\w\.]+)', sql_upper)
            if delete_match:
                table_ref = delete_match.group(1).strip()
                parts = table_ref.split('.')
                table_name = parts[-1].strip()
                if table_name:
                    tables.append(table_name)
        
        # MERGE statement (MERGE INTO ... USING ...)
        if 'MERGE' in sql_upper:
            merge_into_match = re.search(r'MERGE\s+INTO\s+([\w\.]+)', sql_upper)
            if merge_into_match:
                table_ref = merge_into_match.group(1).strip()
                parts = table_ref.split('.')
                table_name = parts[-1].strip()
                if table_name:
                    tables.append(table_name)
            
            merge_using_match = re.search(r'USING\s+([\w\.]+)', sql_upper)
            if merge_using_match:
                table_ref = merge_using_match.group(1).strip()
                parts = table_ref.split('.')
                table_name = parts[-1].strip()
                if table_name:
                    tables.append(table_name)
        
        # Remove duplicates while preserving order
        tables = list(dict.fromkeys(tables))
        
        # Extract columns (basic heuristic for SELECT)
        columns = []
        if sql_type == 'SELECT':
            select_match = re.search(r'SELECT\s+(.*?)\s+FROM', sql_upper)
            if select_match:
                col_text = select_match.group(1).strip()
                if col_text != '*':
                    # Split by comma and clean
                    columns = [c.strip() for c in col_text.split(',')]
                    # Remove function calls like COALESCE, SUM, etc.
                    columns = [c for c in columns if not '(' in c]
        
        return SQLStatement(
            line_number=line_num,
            sql_type=sql_type,
            original_sql=sql_text,
            host_variables=host_vars,
            tables=tables,
            columns=columns,
            indicator_variables=indicator_vars if indicator_vars else None
        )
    
    def _extract_host_variables_with_indicators(self, sql_text: str) -> tuple:
        """
        Extract host variables and identify indicator variable pairs.
        
        In COBOL/DB2, when two host variables appear together without a comma,
        the second is an Indicator Variable for NULL handling:
        - :HV-PHONE :HV-IND-PHONE → HV-PHONE is data, HV-IND-PHONE is indicator
        
        For Java/JDBC migration, indicators map to Short/Integer for null checks.
        
        Args:
            sql_text: SQL statement text
            
        Returns:
            Tuple of (host_variables list, indicator_variables dict)
            indicator_variables maps data_var -> indicator_var
        """
        all_vars = []
        indicator_map = {}
        
        # Extract INTO clause if present (FETCH, SELECT INTO, INSERT)
        into_match = re.search(r'\bINTO\s+(.+?)(?:\s+FROM|\s+VALUES|\s+WHERE|$)', sql_text, re.IGNORECASE)
        
        if into_match:
            into_clause = into_match.group(1).strip()
            
            # Split by comma to get segments
            segments = [s.strip() for s in into_clause.split(',')]
            
            for segment in segments:
                # Find all :VAR patterns in this segment
                vars_in_segment = re.findall(r':([A-Za-z0-9_-]+)', segment)
                
                if len(vars_in_segment) == 2:
                    # Two variables without comma = data + indicator pair
                    data_var = vars_in_segment[0]
                    indicator_var = vars_in_segment[1]
                    all_vars.append(data_var)
                    all_vars.append(indicator_var)
                    indicator_map[data_var] = indicator_var
                elif len(vars_in_segment) == 1:
                    # Single variable, no indicator
                    all_vars.append(vars_in_segment[0])
                elif len(vars_in_segment) > 2:
                    # Multiple vars - treat pairs as data+indicator
                    for i in range(0, len(vars_in_segment), 2):
                        if i + 1 < len(vars_in_segment):
                            data_var = vars_in_segment[i]
                            indicator_var = vars_in_segment[i + 1]
                            all_vars.append(data_var)
                            all_vars.append(indicator_var)
                            indicator_map[data_var] = indicator_var
                        else:
                            all_vars.append(vars_in_segment[i])
        
        # Also extract vars not in INTO clause (e.g., WHERE :param, INSERT VALUES)
        # Get all :VAR patterns not already found
        all_matches = re.findall(r':([A-Za-z0-9_-]+)', sql_text)
        for var in all_matches:
            if var not in all_vars:
                all_vars.append(var)
        
        return (all_vars, indicator_map)
    
    def _clean_continuation_artifacts(self, sql_text: str) -> str:
        """
        Clean COBOL line continuation artifacts from SQL text
        
        Handles the pattern where COBOL splits a string literal:
        - Input:  SELECT 'Error: Inval- -       'id Customer Type'
        - Output: SELECT 'Error: Invalid Customer Type'
        
        The pattern to fix: "- -\\s*'" (hyphen, space(s), hyphen, spaces, quote)
        This should be replaced with nothing to merge the split string.
        
        Args:
            sql_text: Raw SQL text with possible continuation artifacts
            
        Returns:
            Clean SQL text with artifacts removed
        """
        import re
        
        # Pattern 1: Fix split string literals
        # Match: trailing hyphen, continuation line marker, spaces, opening quote
        # Example: 'Inval- -       'id  → becomes 'Invalid
        # The pattern is: hyphen + space(s) + hyphen + space(s) + single quote
        sql_text = re.sub(r"-\s+-\s+'", "", sql_text)
        
        # Pattern 2: Same for double quotes
        sql_text = re.sub(r'-\s+-\s+"', '', sql_text)
        
        # Pattern 3: Fix any remaining double spaces
        sql_text = re.sub(r'\s{2,}', ' ', sql_text)
        
        # Pattern 4: Fix spaces around continuation that didn't have quotes
        # Example: SOME-VARIA- -       BLE becomes SOME-VARIABLE  
        # Match: hyphen at word boundary, spaces, hyphen, spaces (no quote after)
        sql_text = re.sub(r'-\s+-\s+(?=[A-Za-z])', '', sql_text)
        
        return sql_text.strip()



def extract_sql_and_cics(source_path: str) -> Tuple[List[Dict], List[Dict]]:
    """
    Extract SQL statements and CICS commands from COBOL source file.
    Handles both uncommented (original source) and commented (preprocessed) formats.
    
    Args:
        source_path: Path to COBOL source file (original or preprocessed)
        
    Returns:
        Tuple of (sql_statements, cics_commands)
        - sql_statements: List of SQL statement dictionaries
        - cics_commands: List of CICS command dictionaries
    """
    try:
        with open(source_path, 'r', encoding='utf-8') as f:
            source_code = f.read()
    except Exception as e:
        logger.warning(f"Failed to read source file {source_path}: {e}")
        return ([], [])
    
    sql_statements = []
    cics_commands = []
    
    # ========================================================================
    # PATTERN 1: Uncommented CICS (original source)
    # ========================================================================
    # Match: EXEC CICS ... END-EXEC
    cics_pattern = r'EXEC\s+CICS\s+(.*?)END-EXEC'
    
    for match in re.finditer(cics_pattern, source_code, re.IGNORECASE | re.DOTALL):
        cics_text = match.group(1).strip()
        command = _parse_cics_command(cics_text, match.start())
        if command:
            cics_commands.append(command)
            logger.debug(f"  Found uncommented CICS: {command.get('command_type')}")
    
    # ========================================================================
    # PATTERN 2: Commented CICS (preprocessed source)
    # ========================================================================
    # Match: *> [CICS] EXEC CICS ... (may span multiple lines)
    # The preprocessor comments out CICS commands with *> [CICS] prefix
    
    # Split into lines for line-by-line processing
    lines = source_code.split('\n')
    in_cics_block = False
    cics_lines = []
    cics_start_pos = 0
    
    for i, line in enumerate(lines):
        stripped = line.strip()
        
        # Check if this is a CICS comment line
        if '*> [CICS]' in stripped or (in_cics_block and stripped.startswith('*>')):
            if not in_cics_block:
                in_cics_block = True
                cics_lines = []
                cics_start_pos = sum(len(l) + 1 for l in lines[:i])  # Calculate position
            
            # Extract CICS content after *> [CICS] or *>
            if '*> [CICS]' in stripped:
                parts = stripped.split(']', 1)
                if len(parts) > 1:
                    cics_content = parts[1].strip()
                    if cics_content:
                        cics_lines.append(cics_content)
            elif stripped.startswith('*>'):
                # Continuation line
                cics_content = stripped[2:].strip()
                if cics_content:
                    cics_lines.append(cics_content)
            
            # Check if this line completes the CICS command
            if 'END-EXEC' in stripped.upper():
                # Process the complete CICS command
                full_cics = ' '.join(cics_lines)
                
                # Remove EXEC CICS and END-EXEC wrappers
                full_cics_upper = full_cics.upper()
                if 'EXEC CICS' in full_cics_upper:
                    start_idx = full_cics_upper.find('EXEC CICS') + len('EXEC CICS')
                    end_idx = full_cics_upper.rfind('END-EXEC')
                    if end_idx > start_idx:
                        cics_text = full_cics[start_idx:end_idx].strip()
                    else:
                        cics_text = full_cics[start_idx:].replace('END-EXEC', '').strip()
                else:
                    cics_text = full_cics.replace('END-EXEC', '').strip()
                
                if cics_text:
                    command = _parse_cics_command(cics_text, cics_start_pos)
                    if command:
                        cics_commands.append(command)
                        logger.debug(f"  Found commented CICS: {command.get('command_type')}")
                
                in_cics_block = False
                cics_lines = []
        elif in_cics_block:
            # Non-CICS line encountered, end the block
            in_cics_block = False
            cics_lines = []
    
    # ========================================================================
    # SQL EXTRACTION (basic - can be enhanced later)
    # ========================================================================
    # For now, just return empty SQL list
    # The SQLExtractor class handles SQL extraction separately
    
    logger.info(f"✅ Extracted {len(cics_commands)} CICS commands from {source_path}")
    
    return (sql_statements, cics_commands)


def _parse_cics_command(cics_text: str, position: int) -> Optional[Dict]:
    """
    Parse a CICS command and extract metadata.
    
    Args:
        cics_text: CICS command text (without EXEC CICS/END-EXEC wrappers)
        position: Character position in source file
        
    Returns:
        Dictionary with command metadata or None if parsing fails
    """
    if not cics_text.strip():
        return None
    
    # Extract command type (first word)
    parts = cics_text.split()
    if not parts:
        return None
    
    command_type = parts[0].upper()
    
    # Extract parameters
    # CICS parameters are in format: PARAM(VALUE) or PARAM('VALUE')
    parameters = {}
    param_pattern = r'(\w+)\s*\(\s*["\']?([^)"\'\s]+)["\']?\s*\)'
    
    for match in re.finditer(param_pattern, cics_text, re.IGNORECASE):
        param_name = match.group(1).upper()
        param_value = match.group(2).strip().strip('"').strip("'")
        parameters[param_name] = param_value
    
    # Determine resource name and type
    resource_name = None
    resource_type = None
    
    # Common resource parameters
    if 'PROGRAM' in parameters:
        resource_name = parameters['PROGRAM']
        resource_type = 'PROGRAM'
    elif 'MAP' in parameters:
        resource_name = parameters['MAP']
        resource_type = 'MAPSET'
    elif 'MAPSET' in parameters:
        if not resource_name:  # Don't override MAP
            resource_name = parameters['MAPSET']
            resource_type = 'MAPSET'
    elif 'FILE' in parameters:
        resource_name = parameters['FILE']
        resource_type = 'FILE'
    elif 'DATASET' in parameters:
        resource_name = parameters['DATASET']
        resource_type = 'DATASET'
    elif 'QUEUE' in parameters:
        resource_name = parameters['QUEUE']
        resource_type = 'QUEUE'
    
    # Calculate approximate line number (rough estimate)
    line_number = position // 80  # Assume ~80 chars per line
    
    return {
        'command_type': command_type,
        'parameters': parameters,
        'resource_name': resource_name,
        'resource_type': resource_type,
        'line_number': line_number,
        'raw_text': cics_text
    }
