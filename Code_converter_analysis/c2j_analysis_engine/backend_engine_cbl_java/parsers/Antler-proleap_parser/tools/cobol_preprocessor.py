#!/usr/bin/env python3
"""
COBOL Preprocessor - Handles COPY statements before parsing
Expands COPY statements by loading copybook files
"""
import re
import os
from pathlib import Path
from typing import Dict, List, Set, Optional

class CobolPreprocessor:
    # IBM system copybooks that are never shipped with application source.
    # These come from IBM-provided system libraries (CICS, MQ, DB2, IMS, etc.)
    IBM_SYSTEM_COPYBOOKS = {
        # CICS
        'DFHAID', 'DFHBMSCA', 'DFHEIBLK', 'DFHCOMMAREA', 'DFHRESP',
        # IBM MQ
        'CMQODV', 'CMQMDV', 'CMQV', 'CMQTML', 'CMQPMOV', 'CMQGMOV',
        'CMQPMO', 'CMQOD', 'CMQMD', 'CMQGMO',
        # DB2
        'SQLCA', 'SQLDA', 'DCLGEN',
        # IMS
        'DLIUIB', 'DFSVSAMP',
    }

    def __init__(self, copybook_paths: List[str] = None):
        """
        Initialize preprocessor with copybook search paths
        
        Args:
            copybook_paths: List of directories to search for copybooks
        """
        self.copybook_paths = copybook_paths or ['copybooks', '.']
        self.processed_copybooks: Dict[str, Set[str]] = {}  # Track per-section to avoid false circular includes
        self.discovered_copybook_paths: Set[str] = set()  # Cache discovered paths
        self.warnings: List[Dict] = []  # Track warnings for frontend display
        self.current_file: str = None  # Track current file being processed
        self._copybook_file_cache: Dict[str, str] = {}  # Cache: resolved_path -> raw content
        
    def _discover_copybook_paths(self, source_file: str = None) -> List[Path]:
        """
        Dynamically discover copybook directories based on project structure.
        
        Results are cached per source_file directory so repeated COPY statements
        in the same file (or files in the same directory) don't re-scan the
        filesystem.  For a file with 20+ COPY statements this saves significant
        time (each scan walks up 5 levels checking 14 directory patterns).
        
        Args:
            source_file: Source file path for context-aware discovery
            
        Returns:
            List of Path objects to search for copybooks
        """
        # --- Cache key: directory of the source file (or None) ---
        cache_key = str(Path(source_file).parent.resolve()) if source_file else "__no_source__"
        if not hasattr(self, '_copybook_path_cache'):
            self._copybook_path_cache: Dict[str, List[Path]] = {}
        if cache_key in self._copybook_path_cache:
            return self._copybook_path_cache[cache_key]
        
        search_paths = []
        
        # Start with configured paths
        for path in self.copybook_paths:
            search_paths.append(Path(path))
        
        # Add source file directory if provided
        if source_file:
            source_path = Path(source_file)
            source_dir = source_path.parent
            search_paths.append(source_dir)
            
            # Walk up the directory tree to find copybook directories
            current_dir = source_dir
            for _ in range(5):  # Limit search depth
                # Look for common copybook directory patterns
                copybook_patterns = [
                    'copybook', 'copybooks', 'copy', 'COPY', 'COPYBOOK', 'COPYBOOKS',
                    'cpy', 'CPY',
                    'include', 'includes', 'inc', 'INC',
                    'sources', 'SOURCES', 'src', 'SRC'
                ]
                
                for pattern in copybook_patterns:
                    potential_path = current_dir / pattern
                    if potential_path.exists() and potential_path.is_dir():
                        search_paths.append(potential_path)
                        
                        # Also add subdirectories (common, batch, online, etc.)
                        try:
                            for subdir in potential_path.iterdir():
                                if subdir.is_dir():
                                    search_paths.append(subdir)
                        except OSError:
                            pass
                
                # Move up one level
                parent = current_dir.parent
                if parent == current_dir:  # Reached root
                    break
                current_dir = parent
        
        # Remove duplicates while preserving order
        unique_paths = []
        seen = set()
        for path in search_paths:
            path_str = str(path.resolve())
            if path_str not in seen:
                seen.add(path_str)
                unique_paths.append(path)
        
        self._copybook_path_cache[cache_key] = unique_paths
        return unique_paths
        
    def preprocess(self, cobol_code: str, source_file: str = None) -> str:
        """
        Preprocess COBOL code by expanding COPY statements and normalizing syntax
        
        Args:
            cobol_code: Original COBOL source code
            source_file: Path to source file (for relative copybook resolution)
            
        Returns:
            Expanded COBOL code with COPY statements replaced and syntax normalized
        
        Note:
            Warnings are collected in self.warnings for frontend display.
            Use get_warnings() to retrieve them after preprocessing.
        """
        # Reset warnings for this file
        self.warnings = []
        self.current_file = source_file or "unknown"
        self._skip_lines = 0  # For COPY REPLACING continuation line skipping
        
        import time as _time
        _t_preprocess_start = _time.perf_counter()
        
        # Detect trailing sequence numbers on ORIGINAL lines BEFORE any transforms
        # Transforms like _handle_exec_sql create short lines that dilute detection
        original_lines = cobol_code.split('\n')
        self._detected_trailing_seq = self._has_trailing_sequence_numbers(original_lines)
        
        # First, handle EXEC SQL/CICS/DLI blocks (comment them out for parsing)
        cobol_code = self._handle_exec_sql(cobol_code)
        
        # Handle multi-line statement issues before line-by-line processing (conservative mode)
        # Only apply if there are obvious multi-line issues
        if 'EXIT PERFORM' in cobol_code and 'ELSE' in cobol_code:
            cobol_code = self._handle_multiline_issues(cobol_code)
        
        # Handle unsupported COBOL constructs that cause parser failures
        # This normalizes dialect-specific features into parser-compatible forms
        cobol_code = self._handle_exit_constructs(cobol_code)
        cobol_code = self._handle_timestamp_constructs(cobol_code)
        
        # Handle SCREEN SECTION (not needed for Java conversion, causes parser errors with TO clause)
        if 'SCREEN SECTION' in cobol_code.upper():
            cobol_code = self._handle_screen_section(cobol_code)
        
        # Handle REPORT SECTION (not needed for Java conversion, can cause parser errors)
        if 'REPORT SECTION' in cobol_code.upper():
            cobol_code = self._handle_report_section(cobol_code)
        
        # Handle non-standard string concatenation with & operator
        if '&' in cobol_code:
            cobol_code = self._handle_string_concatenation(cobol_code)

        # Handle # inside quoted literals (ProLeap lexer rejects # in NONNUMERICLITERAL)
        # Common in HTML/CSS hex color codes e.g. #33FF5E - replace with space, emit warning
        if '#' in cobol_code:
            cobol_code = self._handle_hash_in_literals(cobol_code)

        # Handle % inside quoted literals (ProLeap lexer rejects % in NONNUMERICLITERAL)
        # Common in HTML/CSS e.g. width:70%, font-size:100%
        if '%' in cobol_code:
            cobol_code = self._handle_percent_in_literals(cobol_code)

        # Detect CICS program (before EXEC blocks are commented out)
        is_cics_program = 'EXEC CICS' in cobol_code.upper()
        
        lines = cobol_code.split('\n')
        
        # UNIFIED COBOL PREPROCESSOR: Handle Column 7 indicators in one pass
        # This handles both:
        #   1. Comments (*) - skip entire line
        #   2. Continuations (-) - stitch strings properly
        # Per manager: "The only robust fix is to go upstream"
        lines = self._preprocess_cobol_lines(lines)
        
        result = []
        leading_comments = []
        in_identification_division = False
        in_id_paragraph_continuation = False
        found_program_id = False
        current_section = "UNKNOWN"  # Track current section for circular include detection
        line_number = 0  # Track line numbers for warning reporting
        
        for line in lines:
            line_number += 1
            original_line = line
            
            # Skip lines consumed by COPY REPLACING
            if hasattr(self, '_skip_lines') and self._skip_lines > 0:
                self._skip_lines -= 1
                continue
            
            # Track current section for better circular include detection
            current_section = self._detect_current_section(line, current_section)
            
            # Track if we're in IDENTIFICATION DIVISION
            if 'IDENTIFICATION DIVISION' in line.upper() or 'ID DIVISION' in line.upper():
                in_identification_division = True
                in_id_paragraph_continuation = False
                result.append(line)
                continue
            elif 'ENVIRONMENT DIVISION' in line.upper() or 'DATA DIVISION' in line.upper() or 'PROCEDURE DIVISION' in line.upper():
                in_identification_division = False
                in_id_paragraph_continuation = False
            
            # Track PROGRAM-ID and add leading comments after it
            if 'PROGRAM-ID' in line.upper():
                found_program_id = True
                in_id_paragraph_continuation = False
                result.append(line)
                # Add any leading comments after PROGRAM-ID
                if leading_comments:
                    result.extend(leading_comments)
                    leading_comments = []
                continue
            
            # 1. Handle unsupported constructs first
            line = self._handle_unsupported_constructs(line)
            
            # 2. Handle complex COPY statement positioning issues (conservative)
            if 'COPY' in line.upper() or line.strip().startswith(('01 ', '77 ', '88 ')):
                line = self._handle_copy_statement_issues(line)
            
            # 3. Normalize comments using enhanced method
            line = self._normalize_comments(line)

            
            # Collect leading comments (before IDENTIFICATION DIVISION)
            if not in_identification_division and not found_program_id:
                stripped = line.strip()
                if stripped.startswith('*') or not stripped:
                    leading_comments.append(line)
                    continue
            
            # 2. Handle AUTHOR paragraph (optional in COBOL-85, not in all parsers)
            # Remove or comment out AUTHOR, INSTALLATION, DATE-WRITTEN, DATE-COMPILED
            if in_identification_division:
                stripped = line.strip().upper()
                if (stripped.startswith('AUTHOR.') or 
                    stripped.startswith('INSTALLATION.') or
                    stripped.startswith('DATE-WRITTEN.') or
                    stripped.startswith('DATE-COMPILED.') or
                    stripped.startswith('SECURITY.')):
                    # Comment out these optional paragraphs using *> (ProLeap format)
                    indent = len(line) - len(line.lstrip())
                    if indent < 6:
                        line = '      *> ' + line.strip()
                    else:
                        line = line[:6] + '*> ' + line[7:].lstrip()
                    # Check if paragraph content is self-contained on this line
                    # e.g. "DATE-WRITTEN. April 2023." has content after keyword that ends with period
                    keyword_end = stripped.find('.') + 1
                    remaining = stripped[keyword_end:].strip()
                    if remaining and remaining.endswith('.'):
                        in_id_paragraph_continuation = False
                    else:
                        in_id_paragraph_continuation = True
                elif in_id_paragraph_continuation:
                    # Comment out continuation lines of optional paragraphs
                    # (e.g., "April 2023" after "DATE-WRITTEN.")
                    if stripped and not stripped.startswith('*'):
                        indent = len(line) - len(line.lstrip())
                        if indent < 6:
                            line = '      *> ' + line.strip()
                        else:
                            line = line[:6] + '*> ' + line[7:].lstrip()
                    if stripped.endswith('.'):
                        in_id_paragraph_continuation = False
            
            # 3. Check if line contains COPY statement
            if self._is_copy_statement(line):
                copybook_name = self._extract_copybook_name(line)
                if copybook_name:
                    # Check for COPY ... REPLACING clause
                    has_replacing = 'REPLACING' in line.upper()
                    
                    # Expand the copybook with section-aware circular detection
                    copybook_content = self._load_copybook(copybook_name, source_file, current_section)
                    if copybook_content:
                        # Handle REPLACING clause if present
                        lines_consumed = 0
                        if has_replacing:
                            # Find current line index in the lines list
                            current_idx = line_number - 1
                            copybook_content, lines_consumed = self._handle_copy_replacing(
                                lines, current_idx, copybook_content
                            )
                        else:
                            # Check if REPLACING is on the NEXT line(s)
                            # (multi-line COPY statement where REPLACING is on continuation)
                            next_idx = line_number  # 0-based index of next line
                            if next_idx < len(lines):
                                next_stripped = lines[next_idx].strip().upper()
                                if next_stripped.startswith('REPLACING') or next_stripped.startswith('=='):
                                    has_replacing = True
                                    # Reconstruct full statement
                                    full_stmt = line + ' ' + lines[next_idx].strip()
                                    lines_consumed = 1
                                    j = next_idx + 1
                                    while j < len(lines) and not full_stmt.rstrip().endswith('.'):
                                        full_stmt += ' ' + lines[j].strip()
                                        lines_consumed += 1
                                        j += 1
                                    # Apply replacements
                                    import re
                                    replacing_pairs = re.findall(
                                        r'==\s*([^=]+?)\s*==\s+BY\s+==\s*([^=]+?)\s*==',
                                        full_stmt, re.IGNORECASE
                                    )
                                    if replacing_pairs:
                                        for old_text, new_text in replacing_pairs:
                                            copybook_content = re.sub(
                                                r'\b' + re.escape(old_text.strip()) + r'\b',
                                                new_text.strip(),
                                                copybook_content,
                                                flags=re.IGNORECASE
                                            )
                        
                        # Add synthetic FD if in FILE SECTION and copybook starts with 01
                        # Skip if content was processed as a program copybook (already has structure)
                        if current_section == "FILE" and '*> COPYBOOK-PROCEDURE-START' not in copybook_content:
                            copybook_content = self._add_synthetic_fd(copybook_content, copybook_name)
                        
                        # Add metadata markers around expanded copybook content
                        # Use *> format (ProLeap comment style) for parser compatibility
                        result.append(f"      *> COPYBOOK-START: {copybook_name}")
                        result.append(f"      *> COPY-STATEMENT: {line.strip()}")
                        result.append(copybook_content.rstrip())
                        result.append(f"      *> COPYBOOK-END: {copybook_name}")
                        
                        # Skip consumed REPLACING continuation lines
                        if lines_consumed > 0:
                            self._skip_lines = lines_consumed
                    else:
                        # GRACEFUL DEGRADATION: Comment out for parser, but record warning for user
                        result.append(f"      *> MISSING COPYBOOK: {line.strip()}")
                        result.append(f"      *> Copybook '{copybook_name}' was not found. Data definitions may be incomplete.")
                        
                        # Record warning for frontend display
                        # IBM system copybooks are expected missing — lower severity
                        is_system = copybook_name.upper() in self.IBM_SYSTEM_COPYBOOKS
                        self._record_warning(
                            line_number=line_number,
                            severity="INFO" if is_system else "WARNING",
                            message=(f"IBM system copybook '{copybook_name}' — provided by mainframe runtime, not application source."
                                     if is_system else
                                     f"Copybook '{copybook_name}' was not found. Data definitions may be incomplete."),
                            warning_type="SYSTEM_DEPENDENCY" if is_system else "MISSING_DEPENDENCY",
                            copybook_name=copybook_name,
                            original_statement=line.strip()
                        )
                else:
                    result.append(line)
            # Handle orphan REPLACING lines (==X== BY ==Y==) that weren't consumed
            elif line.strip().startswith('==') and 'BY' in line.upper() and '==' in line[line.index('==')+2:]:
                result.append(f"      *> REPLACING-CLAUSE: {line.strip()}")
            else:
                result.append(line)
        
        final_code = '\n'.join(result)
        
        # DFHCOMMAREA stub injection for CICS programs
        # When a CICS program does COPY DFHCOMMAREA (an IBM system copybook we skip),
        # the LINKAGE SECTION needs a DFHCOMMAREA definition for the parser.
        # Inject a stub if: (a) CICS program, (b) no DFHCOMMAREA definition found.
        import re as _re
        if is_cics_program:
            code_upper = final_code.upper()
            has_dfhcommarea_def = bool(_re.search(
                r'^\s*01\s+DFHCOMMAREA\b', code_upper, _re.MULTILINE
            ))
            if not has_dfhcommarea_def:
                # Find LINKAGE SECTION and inject after it
                linkage_match = _re.search(
                    r'^(\s*LINKAGE\s+SECTION\s*\.)', final_code, _re.MULTILINE | _re.IGNORECASE
                )
                if linkage_match:
                    insert_pos = linkage_match.end()
                    stub = ('\n      *> DFHCOMMAREA stub injected by preprocessor (CICS system area)'
                            '\n       01 DFHCOMMAREA PIC X(32768).')
                    final_code = final_code[:insert_pos] + stub + final_code[insert_pos:]
                else:
                    # No LINKAGE SECTION exists — inject one before PROCEDURE DIVISION
                    proc_match = _re.search(
                        r'^(\s*PROCEDURE\s+DIVISION)', final_code, _re.MULTILINE | _re.IGNORECASE
                    )
                    if proc_match:
                        insert_pos = proc_match.start()
                        stub = ('       LINKAGE SECTION.\n'
                                '      *> DFHCOMMAREA stub injected by preprocessor (CICS system area)\n'
                                '       01 DFHCOMMAREA PIC X(32768).\n')
                        final_code = final_code[:insert_pos] + stub + final_code[insert_pos:]
        
        _t_preprocess_elapsed = _time.perf_counter() - _t_preprocess_start
        if _t_preprocess_elapsed > 1.0:
            print(f"[PERF] Preprocessor took {_t_preprocess_elapsed:.2f}s for {self.current_file}")
        
        return final_code
    
    def _record_warning(self, line_number: int, severity: str, message: str, 
                       warning_type: str, **extra_data):
        """
        Record a preprocessing warning for frontend display
        
        Args:
            line_number: Line number where issue occurred
            severity: WARNING, ERROR, INFO
            message: Human-readable warning message
            warning_type: Type of warning (MISSING_DEPENDENCY, CIRCULAR_INCLUDE, etc.)
            **extra_data: Additional context (copybook_name, original_statement, etc.)
        """
        warning = {
            "file": self.current_file,
            "line_number": line_number,
            "severity": severity,
            "message": message,
            "type": warning_type,
            **extra_data
        }
        self.warnings.append(warning)
    
    def get_warnings(self) -> List[Dict]:
        """
        Get all warnings collected during preprocessing
        
        Returns:
            List of warning dictionaries with structure:
            {
                "file": str,
                "line_number": int,
                "severity": str,
                "message": str,
                "type": str,
                ... additional context fields
            }
        """
        return self.warnings.copy()
    
    def has_warnings(self) -> bool:
        """Check if any warnings were recorded"""
        return len(self.warnings) > 0
    
    def _detect_current_section(self, line: str, current_section: str) -> str:
        """
        Detect which COBOL section we're currently in for better circular include detection
        
        Args:
            line: Current line being processed
            current_section: Previously detected section
            
        Returns:
            Current section name
        """
        line_upper = line.strip().upper()
        
        # Division detection
        if 'IDENTIFICATION DIVISION' in line_upper or 'ID DIVISION' in line_upper:
            return "IDENTIFICATION"
        elif 'ENVIRONMENT DIVISION' in line_upper:
            return "ENVIRONMENT"
        elif 'DATA DIVISION' in line_upper:
            return "DATA"
        elif 'PROCEDURE DIVISION' in line_upper:
            return "PROCEDURE"
        
        # Section detection within DATA DIVISION
        elif 'WORKING-STORAGE SECTION' in line_upper:
            return "WORKING-STORAGE"
        elif 'LINKAGE SECTION' in line_upper:
            return "LINKAGE"
        elif 'FILE SECTION' in line_upper:
            return "FILE"
        elif 'LOCAL-STORAGE SECTION' in line_upper:
            return "LOCAL-STORAGE"
        elif 'SCREEN SECTION' in line_upper:
            return "SCREEN"
        elif 'REPORT SECTION' in line_upper:
            return "REPORT"
        elif 'COMMUNICATION SECTION' in line_upper:
            return "COMMUNICATION"
        
        return current_section
    
    def _handle_unsupported_constructs(self, line: str) -> str:
        """
        Handle unsupported COBOL constructs by converting them to comments or valid alternatives
        
        Args:
            line: Original COBOL line
            
        Returns:
            Modified line with unsupported constructs handled
        """
        line_upper = line.strip().upper()
        
        # Handle DB2 connection statements
        if 'CONNECT-TO-DB2' in line_upper:
            indent = len(line) - len(line.lstrip())
            return ' ' * indent + '*> ' + line.strip() + ' (DB2 connection - converted to comment)'
        
        # REPORT SECTION is handled by _handle_report_section (block-level)
        
        # Handle various TIME STAMP constructs that are missing periods
        if 'TIME STAMP' in line_upper and not line.rstrip().endswith('.'):
            return line.rstrip() + '.'
        
        # Handle ACCEPT ... FROM TIME STAMP constructs specifically
        if 'ACCEPT' in line_upper and 'FROM TIME STAMP' in line_upper and not line.rstrip().endswith('.'):
            return line.rstrip() + '.'
        
        # Handle standalone STAMP that should be part of TIME STAMP
        if line_upper.strip() == 'STAMP' or line_upper.endswith(' STAMP'):
            # This is likely a continuation issue - add period
            return line.rstrip() + '.'
        
        # EXIT PERFORM and EXIT PARAGRAPH are handled by _handle_exit_constructs
        # Do NOT add periods here - periods inside inline PERFORM blocks break END-PERFORM scope
        
        # Handle complex control flow issues - EXIT PERFORM followed by ELSE
        if 'EXIT PERFORM' in line_upper and 'ELSE' in line_upper:
            # Split the line at EXIT PERFORM and add proper termination
            parts = line.split('EXIT PERFORM')
            if len(parts) > 1:
                # Add period after EXIT PERFORM and continue with ELSE
                return parts[0] + 'EXIT PERFORM.' + parts[1]
        
        # Handle missing periods before ELSE statements
        if line_upper.strip().startswith('ELSE') and not line.strip().startswith('ELSE'):
            # Check if previous construct needs a period (this is tricky without context)
            pass
        
        # Handle missing DOT_FS at PARAGRAPH
        if 'EXIT PARAGRAPH' in line_upper and not line.rstrip().endswith('.'):
            return line.rstrip() + '.'
        
        # Note: Do NOT convert & to AND in MOVE statements.
        # & is used for string concatenation in some COBOL dialects
        # and converting to AND creates invalid syntax: MOVE 'text' AND 'text' TO var
        
        # Handle RETURN-CODE used as a data name (it's a COBOL reserved word/special register)
        # Only rename when it appears as a data definition (with PIC clause on same line or as level item)
        import re
        if re.search(r'\bRETURN-CODE\b', line_upper) and ('PIC ' in line_upper or 'PIC(' in line_upper):
            line = re.sub(r'\bRETURN-CODE\b', 'WS-RETURN-CODE', line, flags=re.IGNORECASE)
        
        # Handle ALTER ... TO PROCEED TO ... (obsolete COBOL construct, not supported by ProLeap)
        # Pattern: ALTER <paragraph> TO [PROCEED TO] <paragraph>
        if re.match(r'\s*ALTER\s+', line_upper):
            alter_match = re.match(r'(\s*)ALTER\s+\S+\s+TO\s+(?:PROCEED\s+TO\s+)?\S+', line, flags=re.IGNORECASE)
            if alter_match:
                indent = len(line) - len(line.lstrip())
                return ' ' * indent + '*> ' + line.strip() + ' (ALTER obsolete - commented out)'
        
        # Handle USAGE POINTER / USAGE IS POINTER (not supported by ProLeap grammar)
        # Rewrite to PIC X(4) which is the equivalent 4-byte address representation
        if 'POINTER' in line_upper and ('USAGE' in line_upper or 'POINTER' in line_upper):
            pointer_match = re.search(r'\bUSAGE\s+(?:IS\s+)?POINTER\b', line, flags=re.IGNORECASE)
            if pointer_match:
                line = line[:pointer_match.start()] + 'PIC X(4)' + line[pointer_match.end():]
        
        return line
    
    def _handle_exit_constructs(self, cobol_code: str) -> str:
        """
        Handle EXIT PARAGRAPH and EXIT PERFORM constructs that the ANTLR
        ProLeap grammar cannot parse. These are valid COBOL-85 extensions
        but not in the grammar.

        Strategy: Replace with CONTINUE which is semantically similar
        and parseable. Preserve original as comment for documentation.

        Error patterns fixed:
          - 'EXIT PARAGRAPH' → extraneous input 'PARAGRAPH' expecting DOT_FS
          - 'EXIT PERFORM'   → no viable alternative at input 'EXIT PERFORM'
        """
        import re
        lines = cobol_code.split('\n')
        result = []

        for line in lines:
            stripped = line.strip().upper()

            # Skip comment lines — don't match EXIT PERFORM inside comments
            # This prevents double-processing when preprocessor runs twice
            if stripped.startswith('*') or stripped.startswith('*>'):
                result.append(line)
                continue

            # Match EXIT PARAGRAPH (with or without period)
            if re.search(r'\bEXIT\s+PARAGRAPH\b', stripped):
                indent = len(line) - len(line.lstrip())
                has_period = line.rstrip().endswith('.')
                period = '.' if has_period else ''
                result.append(' ' * indent + '*> ORIGINAL: ' + line.strip())
                result.append(' ' * indent + 'CONTINUE' + period)
                continue

            # Match EXIT PERFORM (with or without period)
            # But NOT "END-PERFORM" or "EXIT PERFORM CYCLE"
            if re.search(r'\bEXIT\s+PERFORM\b', stripped) and 'END-PERFORM' not in stripped:
                indent = len(line) - len(line.lstrip())
                has_period = line.rstrip().endswith('.')
                period = '.' if has_period else ''
                result.append(' ' * indent + '*> ORIGINAL: ' + line.strip())
                result.append(' ' * indent + 'CONTINUE' + period)
                continue

            result.append(line)

        return '\n'.join(result)
    
    def _handle_timestamp_constructs(self, cobol_code: str) -> str:
        """
        Handle FUNCTION CURRENT-DATE and TIME STAMP constructs that cause
        'extraneous input STAMP expecting DOT_FS' errors.
        
        The issue is that identifiers containing 'STAMP' or multi-word
        constructs like 'TIME STAMP' confuse the lexer.
        
        Strategy: Normalize TIME STAMP → TIME-STAMP (hyphenated) and
        ensure ACCEPT FROM constructs have proper periods.
        
        Error patterns fixed:
          - extraneous input 'STAMP' expecting DOT_FS
          - mismatched input 'LOG-TIMESTAMP' expecting <EOF>
        """
        import re
        lines = cobol_code.split('\n')
        result = []
        
        for line in lines:
            modified = line
            stripped = line.strip().upper()
            
            # Fix "TIME STAMP" → "TIME-STAMP" (two words to hyphenated)
            if 'TIME STAMP' in stripped:
                modified = re.sub(r'\bTIME\s+STAMP\b', 'TIME-STAMP', modified, flags=re.IGNORECASE)
            
            # Fix ACCEPT ... FROM DATE/TIME/DAY constructs missing periods
            if 'ACCEPT' in stripped and 'FROM' in stripped:
                if any(kw in stripped for kw in ['DATE', 'TIME', 'DAY', 'DAY-OF-WEEK']):
                    if not modified.rstrip().endswith('.'):
                        modified = modified.rstrip() + '.'
            
            # Fix standalone STAMP on a line (continuation artifact)
            if stripped == 'STAMP' or stripped == 'STAMP.':
                indent = len(line) - len(line.lstrip())
                result.append(' ' * indent + '*> ORIGINAL: ' + line.strip())
                result.append(' ' * indent + 'CONTINUE.')
                continue
            
            result.append(modified)
        
        return '\n'.join(result)
    
    def _handle_screen_section(self, cobol_code: str) -> str:
        """
        Comment out SCREEN SECTION which is not needed for COBOL-to-Java conversion
        and often causes ANTLR parser errors (e.g., 'extraneous input TO').
        
        The SCREEN SECTION defines terminal screen layouts which have no equivalent
        in Java/Spring Boot applications. Removing it prevents parser failures
        on screen-specific clauses like TO, FROM, USING in screen entries.
        
        Lines are commented with '*' in column 7 (standard COBOL comment indicator)
        so that _preprocess_cobol_lines reliably strips them regardless of indent.
        """
        import re
        lines = cobol_code.split('\n')
        result = []
        in_screen_section = False
        
        for line in lines:
            stripped = line.strip().upper()
            
            if re.search(r'\bSCREEN\s+SECTION\b', stripped):
                in_screen_section = True
                # Use column 7 = '*' so _preprocess_cobol_lines always strips it
                result.append('      * ' + line.strip())
                continue
            
            if in_screen_section:
                exit_keywords = [
                    'PROCEDURE DIVISION', 'WORKING-STORAGE SECTION',
                    'LINKAGE SECTION', 'LOCAL-STORAGE SECTION',
                    'FILE SECTION', 'REPORT SECTION',
                    'COMMUNICATION SECTION', 'IDENTIFICATION DIVISION',
                    'ID DIVISION', 'ENVIRONMENT DIVISION', 'DATA DIVISION'
                ]
                if any(kw in stripped for kw in exit_keywords):
                    in_screen_section = False
                    result.append(line)
                    continue
                
                if stripped and not stripped.startswith('*'):
                    # Use column 7 = '*' for reliable stripping
                    result.append('      * ' + line.strip())
                else:
                    result.append(line)
                continue
            
            result.append(line)
        
        return '\n'.join(result)
    
    def _handle_report_section(self, cobol_code: str) -> str:
        """
        Comment out REPORT SECTION which is not needed for COBOL-to-Java conversion
        and can cause ANTLR parser errors.
        
        Lines are commented with '*' in column 7 so _preprocess_cobol_lines strips them.
        """
        import re
        lines = cobol_code.split('\n')
        result = []
        in_report_section = False
        
        for line in lines:
            stripped = line.strip().upper()
            
            if re.search(r'\bREPORT\s+SECTION\b', stripped):
                in_report_section = True
                result.append('      * ' + line.strip())
                continue
            
            if in_report_section:
                exit_keywords = [
                    'PROCEDURE DIVISION', 'WORKING-STORAGE SECTION',
                    'LINKAGE SECTION', 'LOCAL-STORAGE SECTION',
                    'FILE SECTION', 'SCREEN SECTION',
                    'COMMUNICATION SECTION', 'IDENTIFICATION DIVISION',
                    'ID DIVISION', 'ENVIRONMENT DIVISION', 'DATA DIVISION'
                ]
                if any(kw in stripped for kw in exit_keywords):
                    in_report_section = False
                    result.append(line)
                    continue
                
                if stripped and not stripped.startswith('*'):
                    result.append('      * ' + line.strip())
                else:
                    result.append(line)
                continue
            
            result.append(line)
        
        return '\n'.join(result)
    
    def _handle_value_to_ranges(self, cobol_code: str) -> str:
        """
        Handle VALUE ... TO ... range clauses in data definitions.
        
        The ANTLR ProLeap grammar supports VALUE x THRU y and VALUE x THROUGH y
        but does NOT support VALUE x TO y.  The TO keyword (token 495) is not
        accepted by the dataValueIntervalTo rule (which only accepts THROUGH/THRU
        tokens 489/490), causing 'extraneous input TO' errors.
        
        Strategy: On lines containing a VALUE clause, convert TO → THRU within
        the VALUE clause portion only.  This preserves range semantics.
        OCCURS x TO y is left untouched (the grammar handles that TO natively).
        """
        import re
        lines = cobol_code.split('\n')
        result = []
        
        for line in lines:
            stripped = line.strip().upper()
            
            # Skip comment lines
            if stripped.startswith('*') or stripped.startswith('*>'):
                result.append(line)
                continue
            
            # Only process lines that contain both VALUE and TO
            if 'VALUE' not in stripped or ' TO ' not in stripped:
                result.append(line)
                continue
            
            # Replace TO → THRU only within VALUE clause context
            # Pattern: VALUE [IS] <val> TO <val> [<val> TO <val>]...
            # We match from VALUE through the range expressions
            modified = re.sub(
                r'(\bVALUE\b(?:\s+IS)?\s+(?:\'[^\']*\'|"[^"]*"|\S+))\s+TO\s+',
                r'\1 THRU ',
                line, flags=re.IGNORECASE
            )
            # Handle subsequent ranges in multi-range VALUE clauses
            # e.g., VALUE 1 THRU 5 8 TO 12 → VALUE 1 THRU 5 8 THRU 12
            # After first pass, remaining TO patterns between literals are also ranges
            if 'VALUE' in modified.upper() and ' TO ' in modified.upper():
                # Only replace TO that follows a literal/word (not OCCURS TO)
                modified = re.sub(
                    r'((?:\'[^\']*\'|"[^"]*"|\b\d+\b|\b[A-Z][-A-Z0-9]*\b))\s+TO\s+((?:\'[^\']*\'|"[^"]*"|\b\d+\b|\b[A-Z][-A-Z0-9]*\b))',
                    r'\1 THRU \2',
                    modified, flags=re.IGNORECASE
                )
            
            result.append(modified)
        
        return '\n'.join(result)

    def _handle_hash_in_literals(self, cobol_code: str) -> str:
        """
        Replace # inside quoted literals with space. ProLeap COBOL lexer rejects #
        in NONNUMERICLITERAL (token recognition error). Common in HTML/CSS hex
        color codes e.g. #33FF5E in VALUE clauses.
        Emits a warning when replacement occurs.
        """
        lines = cobol_code.split('\n')
        result = []
        replacement_count = 0

        for line in lines:
            stripped = line.strip()
            # Skip comment lines
            if stripped.startswith('*') or stripped.startswith('*>') or not stripped:
                result.append(line)
                continue
            # Only process lines that contain #
            if '#' not in line:
                result.append(line)
                continue

            # Replace # only when inside quoted strings (single or double)
            out = []
            i = 0
            in_string = False
            quote_char = None
            while i < len(line):
                c = line[i]
                if not in_string:
                    if c in ("'", '"'):
                        in_string = True
                        quote_char = c
                        out.append(c)
                    else:
                        out.append(c)
                else:
                    if c == quote_char:
                        if i + 1 < len(line) and line[i + 1] == quote_char:
                            out.append(c)
                            out.append(c)
                            i += 1
                        else:
                            in_string = False
                            out.append(c)
                    elif c == '#':
                        out.append(' ')
                        replacement_count += 1
                    else:
                        out.append(c)
                i += 1

            result.append(''.join(out))

        if replacement_count > 0:
            self.warnings.append({
                "type": "preprocessor",
                "message": f"Replaced {replacement_count} '#' character(s) in quoted literals (ProLeap lexer limitation). Output may differ from source.",
                "severity": "info",
            })

        return '\n'.join(result)

    def _handle_percent_in_literals(self, cobol_code: str) -> str:
        """
        Replace % inside quoted literals with space. ProLeap COBOL lexer rejects %
        in NONNUMERICLITERAL (token recognition error). Common in HTML/CSS e.g.
        width:70%, font-size:100% in VALUE clauses.
        Emits a warning when replacement occurs.
        """
        lines = cobol_code.split('\n')
        result = []
        replacement_count = 0

        for line in lines:
            stripped = line.strip()
            # Skip comment lines
            if stripped.startswith('*') or stripped.startswith('*>') or not stripped:
                result.append(line)
                continue
            # Only process lines that contain %
            if '%' not in line:
                result.append(line)
                continue

            # Replace % only when inside quoted strings (single or double)
            out = []
            i = 0
            in_string = False
            quote_char = None
            while i < len(line):
                c = line[i]
                if not in_string:
                    if c in ("'", '"'):
                        in_string = True
                        quote_char = c
                        out.append(c)
                    else:
                        out.append(c)
                else:
                    if c == quote_char:
                        if i + 1 < len(line) and line[i + 1] == quote_char:
                            out.append(c)
                            out.append(c)
                            i += 1
                        else:
                            in_string = False
                            out.append(c)
                    elif c == '%':
                        out.append(' ')
                        replacement_count += 1
                    else:
                        out.append(c)
                i += 1

            result.append(''.join(out))

        if replacement_count > 0:
            self.warnings.append({
                "type": "preprocessor",
                "message": f"Replaced {replacement_count} '%' character(s) in quoted literals (ProLeap lexer limitation). Output may differ from source.",
                "severity": "info",
            })

        return '\n'.join(result)

    def _handle_string_concatenation(self, cobol_code: str) -> str:
        """
        Handle non-standard string concatenation using & operator.
        Some COBOL dialects use & to concatenate string literals across lines:
            MOVE 'text1' &
                 'text2' &
                 'text3'
              TO variable.

        Convert to a single MOVE with concatenated string.
        """
        import re
        lines = cobol_code.split('\n')
        result = []
        i = 0

        while i < len(lines):
            line = lines[i]
            stripped = line.rstrip()

            # Detect MOVE statement with string ending in &
            if re.search(r"\bMOVE\b", line, re.IGNORECASE) and stripped.endswith('&'):
                indent = len(line) - len(line.lstrip())
                # Collect all string parts
                string_parts = re.findall(r"'([^']*)'", stripped)
                j = i + 1

                # Continue collecting lines that are part of the concatenation
                while j < len(lines):
                    next_line = lines[j].rstrip()
                    next_stripped = next_line.strip()

                    # Check if this line has string literals
                    parts = re.findall(r"'([^']*)'", next_stripped)
                    if parts:
                        string_parts.extend(parts)

                    # Check if this line ends with & (more to come)
                    if next_stripped.endswith('&'):
                        j += 1
                        continue

                    # Check if this line has TO clause
                    to_match = re.search(r'\bTO\b\s+(\S+)', next_stripped, re.IGNORECASE)
                    if to_match:
                        target = next_stripped[to_match.start():]
                        combined = ''.join(string_parts)
                        result.append(f"{' ' * indent}MOVE '{combined}'")
                        result.append(f"{' ' * (indent + 2)}{target}")
                        j += 1
                        break

                    # Line has strings but no TO and no & — check next line for TO
                    if parts and not next_stripped.endswith('&'):
                        # Look ahead for TO on next line
                        if j + 1 < len(lines):
                            lookahead = lines[j + 1].strip()
                            to_match2 = re.search(r'\bTO\b\s+(\S+)', lookahead, re.IGNORECASE)
                            if to_match2:
                                target = lookahead[to_match2.start():]
                                combined = ''.join(string_parts)
                                result.append(f"{' ' * indent}MOVE '{combined}'")
                                result.append(f"{' ' * (indent + 2)}{target}")
                                j += 2
                                break

                    j += 1
                    break  # Safety: don't loop forever

                i = j
                continue

            result.append(line)
            i += 1

        return '\n'.join(result)

    def _handle_copy_replacing(self, lines: list, line_idx: int, copybook_content: str) -> tuple:
        """
        Handle COPY ... REPLACING clause by applying text replacements to copybook content.
        
        Args:
            lines: All preprocessed lines
            line_idx: Current line index (the COPY statement line)
            copybook_content: Expanded copybook content
            
        Returns:
            Tuple of (modified_content, lines_consumed) where lines_consumed is
            the number of additional lines consumed by the REPLACING clause
        """
        import re
        copy_line = lines[line_idx]
        
        # Check if REPLACING is on this line or subsequent lines
        full_statement = copy_line
        consumed = 0
        
        # Collect the full COPY ... REPLACING statement (may span multiple lines)
        if 'REPLACING' in copy_line.upper():
            # REPLACING is on the same line as COPY
            j = line_idx + 1
            while j < len(lines) and not full_statement.rstrip().endswith('.'):
                full_statement += ' ' + lines[j].strip()
                consumed += 1
                j += 1
        
        # Extract REPLACING pairs: ==old== BY ==new==
        replacing_pairs = re.findall(
            r'==\s*([^=]+?)\s*==\s+BY\s+==\s*([^=]+?)\s*==',
            full_statement, re.IGNORECASE
        )
        
        if replacing_pairs and copybook_content:
            for old_text, new_text in replacing_pairs:
                old_text = old_text.strip()
                new_text = new_text.strip()
                # Apply replacement to copybook content (case-insensitive)
                copybook_content = re.sub(
                    r'\b' + re.escape(old_text) + r'\b',
                    new_text,
                    copybook_content,
                    flags=re.IGNORECASE
                )
        
        return copybook_content, consumed

    def _add_synthetic_fd(self, copybook_content: str, copybook_name: str) -> str:
        """
        Add a synthetic FD entry before copybook content in FILE SECTION
        when the copybook starts with 01 level record (no FD).
        
        The ProLeap COBOL grammar requires FD before 01 records in FILE SECTION.
        Some source code uses COPY in FILE SECTION without FD entries.
        
        Args:
            copybook_content: Expanded copybook content
            copybook_name: Name of the copybook
            
        Returns:
            Content with synthetic FD prepended if needed
        """
        import re
        lines = copybook_content.split('\n')
        
        # Find first non-comment, non-empty line
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith('*'):
                continue
            # Check if first code line starts with 01 level
            if re.match(r'^01\s+', stripped):
                # Extract record name for the FD
                record_match = re.match(r'^01\s+([A-Za-z0-9\-]+)', stripped)
                if record_match:
                    record_name = record_match.group(1)
                    # Create synthetic FD using copybook name as file descriptor
                    fd_name = copybook_name.upper() + '-FILE'
                    synthetic_fd = f"       FD  {fd_name}.\n"
                    synthetic_fd += f"      *> Synthetic FD added for copybook {copybook_name} in FILE SECTION"
                    return synthetic_fd + '\n' + copybook_content
            break  # Only check first code line
        
        return copybook_content

    def _handle_copy_statement_issues(self, line: str) -> str:
        """
        Handle complex COPY statement positioning and syntax issues
        """
        line_upper = line.strip().upper()

        if line_upper.startswith('COPY '):
            # Don't add period to COPY ... REPLACING (multi-line statement)
            if 'REPLACING' in line_upper:
                return line

            # Check if COPY statement is properly terminated
            if not line.rstrip().endswith('.'):
                line = line.rstrip() + '.'

            # Simple COPY statement - ensure proper formatting
            stripped = line.strip()
            if stripped.upper().startswith('COPY ') and len(stripped.split()) == 2:
                copybook_name = stripped.split()[1].rstrip('.')
                line = f"       COPY {copybook_name}."

        # Handle level numbers that might be mispositioned
        if line_upper.strip().startswith(('01 ', '77 ', '88 ')):
            stripped = line.strip()
            if not line.startswith('       '):
                line = '       ' + stripped

        return line
    
    def _has_trailing_sequence_numbers(self, raw_lines: List[str]) -> bool:
        """
        Detect if COBOL file uses trailing sequence numbers in columns 73-80.
        
        Old IBM mainframe format places 8-digit sequence numbers (e.g. 00010000,
        00020000) in columns 73-80.  We sample the first non-empty, non-comment
        lines that are at least 80 characters long and check whether columns 73-80
        are all digits.
        
        Returns:
            True if trailing sequence numbers are detected.
        """
        hits = 0
        checked = 0
        for line in raw_lines:
            if checked >= 20:
                break
            # Strip trailing whitespace/CR/LF for consistent column checks
            stripped = line.rstrip()
            if len(stripped) < 80:
                continue
            # Skip blank lines and comment lines (col 7 = * or /)
            if not stripped.strip():
                continue
            if stripped[6] in ('*', '/'):
                continue
            # Check exactly columns 73-80 (0-indexed 72:80)
            trailing = stripped[72:80]
            checked += 1
            if trailing.isdigit():
                hits += 1
        # If ≥60 % of sampled lines have trailing digits → file uses them
        return checked > 0 and (hits / checked) >= 0.6

    def _get_literal_quote_type(self, pending_stripped: str) -> Optional[str]:
        """
        Infer whether we're continuing a single- or double-quoted non-numeric literal.
        COBOL rule: only the same quote that opened the literal should be stripped
        on continuation; the other quote (e.g. " inside ') is content.
        Returns "'" for single-quoted, '"' for double-quoted, None if not in a literal.
        """
        in_single = False
        in_double = False
        i = 0
        while i < len(pending_stripped):
            c = pending_stripped[i]
            if c == "'" and not in_double:
                if i + 1 < len(pending_stripped) and pending_stripped[i + 1] == "'":
                    i += 2  # skip escaped ''
                    continue
                in_single = not in_single
            elif c == '"' and not in_single:
                if i + 1 < len(pending_stripped) and pending_stripped[i + 1] == '"':
                    i += 2  # skip escaped ""
                    continue
                in_double = not in_double
            i += 1
        if in_single:
            return "'"
        if in_double:
            return '"'
        return None

    def _preprocess_cobol_lines(self, raw_lines: List[str]) -> List[str]:
        """
        COMPREHENSIVE COBOL PREPROCESSOR
        
        Per manager's strategy - handles all COBOL formatting in one pass:
          1. Sequence Numbers (Cols 1-6) - IGNORED (solves 000200 error)
          2. Trailing Sequence Numbers (Cols 73-80) - STRIPPED when detected
          3. Comments (Col 7 = '*') - SKIP ENTIRELY (solves *XEC SQL)
          4. Page breaks (Col 7 = '/') - SKIP
          5. Continuations (Col 7 = '-') - MERGED (solves split strings)
          6. SQL Comments (--) - STRIPPED per-line BEFORE joining
        
        Args:
            raw_lines: Raw COBOL source lines
            
        Returns:
            Preprocessed lines with proper COBOL structure
        """
        # Use pre-detected trailing seq flag if available (detected on original lines
        # before transforms that may dilute the detection ratio)
        has_trailing_seq = getattr(self, '_detected_trailing_seq', self._has_trailing_sequence_numbers(raw_lines))
        
        cleaned_lines = []
        pending_line = None  # Buffer for handling continuations
        
        for line in raw_lines:
            # 1. Handle Short/Empty Lines
            if len(line.strip()) == 0:
                if pending_line is not None:
                    cleaned_lines.append(pending_line)
                    pending_line = None
                cleaned_lines.append(line)
                continue
            
            # Pad line to at least 7 chars to avoid index errors
            padded_line = line.ljust(80) if len(line) < 80 else line
            
            # Strip trailing sequence numbers (cols 73-80) if file uses them
            # Only truncate lines that originally had content beyond col 72
            # (don't truncate short lines that were padded with spaces)
            if has_trailing_seq and len(line.rstrip()) > 72:
                padded_line = padded_line[:72]
            elif not has_trailing_seq and len(line) > 72:
                # Even without sequence numbers, mainframe files often have
                # whitespace padding beyond col 72. Strip it so the parser
                # doesn't see garbage in the identification area (cols 73-80).
                # Only truncate if cols 73+ are purely whitespace (no real content).
                beyond_72 = line[72:]
                if beyond_72.strip() == '':
                    padded_line = padded_line[:72]
            
            # 2. Extract Key Areas per COBOL fixed format
            # Note: Columns 1-6 are sequence numbers (IGNORED by parser)
            # Column 7 is the indicator column
            # Columns 8-72 are actual code (Area A starts at 8, Area B at 12)
            col_7 = padded_line[6]  # The indicator column (0-indexed)
            area_b = padded_line[7:].rstrip()  # Code area (cols 8+)
            
            # 3. Handle Comments (Col 7 = '*') - SKIP ENTIRELY
            # This solves the "*XEC SQL" false positive
            if col_7 == '*':
                continue
                
            # 4. Handle Slash Comments/Page breaks (Col 7 = '/')
            if col_7 == '/':
                continue
            
            # 5. Handle Line Continuation (Col 7 = '-')
            if col_7 == '-':
                # This is a continuation line - stitch to pending buffer
                # COBOL String Split: "...Inval-" then "- 'id..."
                # Step A: Remove leading quote ONLY when it matches the literal type we're continuing.
                # Stripping the other quote (e.g. " inside COBOL ') corrupts nested literals (HTML attributes).
                clean_continuation = area_b.lstrip()
                if pending_line is not None:
                    pending_stripped = pending_line.rstrip()
                    literal_quote = self._get_literal_quote_type(pending_stripped)
                    if literal_quote is not None and clean_continuation.startswith(literal_quote):
                        clean_continuation = clean_continuation[1:]
                else:
                    if clean_continuation.startswith("'"):
                        clean_continuation = clean_continuation[1:]
                    elif clean_continuation.startswith('"'):
                        clean_continuation = clean_continuation[1:]
                
                # Step B: Remove trailing hyphen/quote from previous buffer
                if pending_line is not None:
                    pending_stripped = pending_line.rstrip()
                    # Check if buffer ends with quote (string split case)
                    if pending_stripped.endswith("'") or pending_stripped.endswith('"'):
                        pending_stripped = pending_stripped[:-1]
                    # Remove trailing hyphen if present (inside string split)
                    if pending_stripped.endswith('-'):
                        pending_stripped = pending_stripped[:-1]
                    pending_line = pending_stripped + clean_continuation
                else:
                    # No pending line, reconstruct with proper columns
                    pending_line = padded_line[:7] + clean_continuation
                continue
            
            # 6. Normal line processing
            # NOTE: SQL line comments (--) are stripped ONLY in SQL block processing,
            # not here, because COBOL strings can contain '--' characters legitimately
            # (e.g., DISPLAY "---------+---").
            
            # Flush pending buffer if exists
            if pending_line is not None:
                cleaned_lines.append(pending_line)
                pending_line = None
            
            # Reconstruct line: handle sequence numbers in columns 1-6
            # COBOL sequence numbers are digits in cols 1-6, which ANTLR can't parse
            seq_area = padded_line[0:6]
            
            # Detect if cols 1-6 contain sequence numbers (all digits or spaces)
            if seq_area.strip().isdigit() or seq_area.strip() == '':
                seq_val = seq_area.strip()
                
                # Check if this is actually a COBOL level number in non-standard indentation
                # (e.g., "   05 LOG-TIMESTAMP PIC X(26)." where 05 starts at column 4)
                # Level numbers: 01-49, 66, 77, 88
                # If area_b starts with a data name (letter), this is likely a data definition
                # not a sequence number
                is_level_number = False
                if seq_val and seq_val.isdigit():
                    level = int(seq_val)
                    if level in (66, 77, 88) or (1 <= level <= 49):
                        # Check if area_b starts with a data name or FILLER
                        area_b_stripped = area_b.strip()
                        if area_b_stripped and (area_b_stripped[0].isalpha() or area_b_stripped.upper().startswith('FILLER')):
                            is_level_number = True
                
                if is_level_number:
                    # Reformat to proper COBOL fixed format: level number at column 8+
                    level_str = seq_val.zfill(2)  # Ensure 2-digit level number
                    output_line = f'       {level_str} {area_b.strip()}'
                else:
                    # Strip sequence numbers, keep only col 7 + area B
                    # Replace seq area with spaces to maintain column positions
                    output_line = '      ' + padded_line[6:7] + area_b
            else:
                # No sequence numbers, keep original structure
                output_line = padded_line[:7] + area_b
            
            if area_b:  # Only add if there's content
                # Hold in pending so next line can merge if it's a continuation
                pending_line = output_line
            else:
                # If cols 1-6 were sequence numbers, output blank line (don't keep original)
                if seq_area.strip().isdigit() and seq_area.strip():
                    cleaned_lines.append('')
                else:
                    cleaned_lines.append(line)  # Keep original if no modification
        
        # Flush any remaining pending line
        if pending_line is not None:
            cleaned_lines.append(pending_line)
        
        return cleaned_lines
    
    def _handle_line_continuation(self, lines: List[str]) -> List[str]:
        """
        REQ-01: Handle COBOL line continuation (hyphen in Column 7)
        
        When a hyphen (-) appears in Column 7, it indicates the current line
        is a continuation of the previous line's literal or non-numeric value.
        
        Example:
            MOVE 'Error: Invalid C-
     -      'ustomer ID' TO ERR-MSG.
        
        Becomes:
            MOVE 'Error: Invalid Customer ID' TO ERR-MSG.
        
        Args:
            lines: List of COBOL source lines
            
        Returns:
            Modified lines with continuations merged
        """
        result = []
        i = 0
        
        while i < len(lines):
            current_line = lines[i]
            
            # Check if NEXT line has continuation marker in Column 7 (index 6)
            if i + 1 < len(lines):
                next_line = lines[i + 1]
                
                # Column 7 is index 6 (0-indexed), check for hyphen
                if len(next_line) > 6 and next_line[6] == '-':
                    # This is a continuation - merge the lines
                    merged = self._merge_continuation_lines(current_line, next_line)
                    
                    # Check if there are more continuation lines
                    i += 2
                    while i < len(lines) and len(lines[i]) > 6 and lines[i][6] == '-':
                        merged = self._merge_continuation_lines(merged, lines[i])
                        i += 1
                    
                    result.append(merged)
                    continue
            
            result.append(current_line)
            i += 1
        
        return result
    
    def _merge_continuation_lines(self, line1: str, line2: str) -> str:
        """
        Merge two COBOL continuation lines with proper string literal stitching
        
        COBOL String Continuation Rules:
        - Line 1 ends with incomplete literal: SELECT 'Error: Inval-
        - Line 2 has '-' in Column 7, then spaces, then 'id Customer Type'
        - Result: SELECT 'Error: Invalid Customer Type'
        
        The Fix (per manager feedback):
        1. Remove trailing hyphen from the word in Line 1 (if inside string)
        2. Remove the '-' in Column 7 of Line 2
        3. Remove all spaces until the first quote
        4. Remove that first quote
        5. Concatenate
        
        Args:
            line1: First line (incomplete)
            line2: Continuation line (has hyphen in Column 7)
            
        Returns:
            Merged line with proper literal concatenation
        """
        import re
        
        line1_stripped = line1.rstrip()
        
        # Get content after Column 7 (index 7+) from line2
        line2_after_col7 = line2[7:] if len(line2) > 7 else ""
        
        # Check if we're inside an unclosed string literal in line1
        single_count = line1_stripped.count("'")
        double_count = line1_stripped.count('"')
        
        # Handle single-quoted string continuation
        if single_count % 2 == 1:  # Unclosed single quote
            # Line 1 is inside a string literal
            # Check if line1 ends with a hyphen (inside the string)
            if line1_stripped.endswith('-'):
                # Remove the trailing hyphen from line1
                line1_fixed = line1_stripped[:-1]
            else:
                line1_fixed = line1_stripped
            
            # Line 2: Skip spaces and the opening quote
            # Pattern: spaces followed by quote, then content
            match = re.match(r"\s*'(.*)", line2_after_col7)
            if match:
                # Get everything after the opening quote
                line2_content = match.group(1)
                # Merge: line1 (without trailing -) + line2 content
                return line1_fixed + line2_content
            else:
                # No quote found, just concatenate after stripping spaces
                return line1_fixed + line2_after_col7.lstrip()
        
        # Handle double-quoted string continuation
        elif double_count % 2 == 1:  # Unclosed double quote
            if line1_stripped.endswith('-'):
                line1_fixed = line1_stripped[:-1]
            else:
                line1_fixed = line1_stripped
            
            match = re.match(r'\s*"(.*)', line2_after_col7)
            if match:
                line2_content = match.group(1)
                return line1_fixed + line2_content
            else:
                return line1_fixed + line2_after_col7.lstrip()
        
        # Not inside a string - simple concatenation
        # Just remove Column 7 hyphen and extra spaces
        return line1_stripped + " " + line2_after_col7.lstrip()

    def _filter_cobol_comment_lines(self, lines: List[str]) -> List[str]:
        """
        Filter out COBOL comment lines (Column 7 = '*')
        
        This must be done BEFORE SQL extraction to prevent breaking
        legitimate SQL like SELECT * or Price * Qty.
        
        Per manager feedback: "The only robust fix is to go upstream"
        
        Args:
            lines: List of COBOL source lines
            
        Returns:
            Lines with Column 7 comment lines removed
        """
        cleaned_lines = []
        for line in lines:
            # Check if line is long enough to have Column 7
            if len(line) > 6:
                # If Column 7 (index 6) is '*', skip this line
                if line[6] == '*':
                    continue
            cleaned_lines.append(line)
        return cleaned_lines

    def _handle_multiline_issues(self, cobol_code: str) -> str:
        """
        Handle multi-line statement issues that cause parsing problems (CONSERVATIVE MODE)

        IMPORTANT: Do NOT add periods before ELSE/END-IF — this breaks inline
        IF/ELSE/END-IF blocks by terminating the IF sentence prematurely.
        """
        lines = cobol_code.split('\n')
        result = []
        i = 0

        while i < len(lines):
            line = lines[i]
            line_upper = line.strip().upper()

            # Handle single-line EXIT PERFORM ELSE (very specific case)
            if ('EXIT PERFORM' in line_upper and 'ELSE' in line_upper and 
                line_upper.count('EXIT PERFORM') == 1 and line_upper.count('ELSE') == 1):
                parts = line.split('EXIT PERFORM')
                if len(parts) == 2:
                    result.append(parts[0] + 'EXIT PERFORM')
                    remaining = parts[1].strip()
                    if remaining:
                        indent = len(line) - len(line.lstrip())
                        result.append(' ' * indent + remaining)
                    i += 1
                    continue

            result.append(line)
            i += 1

        return '\n'.join(result)
    
    def _normalize_comments(self, line: str) -> str:
        """
        Normalize various COBOL comment formats to be ANTLR-compatible
        
        Args:
            line: Original line with potential comments
            
        Returns:
            Normalized line with ANTLR-compatible comments
        """
        # Handle different comment formats
        stripped = line.lstrip()
        
        # Traditional COBOL comments (column 7 = *)
        if len(line) >= 7 and line[6] == '*':
            # Check if this is a comment indicator (not part of code like multiplication)
            prefix = line[:6]
            # Accept if prefix is empty, all spaces, or contains only digits/spaces (sequence number)
            if prefix.strip() == '' or prefix.replace(' ', '').isdigit() or all(c in ' 0123456789' for c in prefix):
                # Convert to *> format for ANTLR compatibility
                return line[:6] + '*> ' + line[7:]
        
        # Handle ** comments (convert to *>)
        if stripped.startswith('**'):
            indent = len(line) - len(stripped)
            return ' ' * indent + '*> ' + stripped[2:].lstrip()
        
        # Handle single * comments at start of line (but not *>)
        if stripped.startswith('*') and not stripped.startswith('*>'):
            indent = len(line) - len(stripped)
            return ' ' * indent + '*> ' + stripped[1:].lstrip()
        
        # Ensure *> comments have proper spacing
        if '*>' in line:
            idx = line.find('*>')
            if idx != -1:
                after_comment = line[idx+2:]
                if after_comment and not after_comment[0].isspace():
                    # Add space after *>
                    line = line[:idx+2] + ' ' + after_comment
                elif not after_comment or after_comment.strip() == '':
                    # Empty comment line - add a space
                    line = line[:idx+2] + ' '
        
        return line
        if '*>' in line:
            idx = line.find('*>')
            if idx != -1:
                after_comment = line[idx+2:]
                if after_comment and not after_comment[0].isspace():
                    # Add space after *>
                    line = line[:idx+2] + ' ' + after_comment
                elif not after_comment or after_comment.strip() == '':
                    # Empty comment line - add a space
                    line = line[:idx+2] + ' '
        
        return line
    
    def _is_copy_statement(self, line: str) -> bool:
        """Check if line contains a COPY statement"""
        # Remove leading spaces and check for COPY keyword
        stripped = line.strip()
        return stripped.upper().startswith('COPY ') and not stripped.upper().startswith('COPY-')
    
    def _extract_copybook_name(self, line: str) -> str:
        """Extract copybook name from COPY statement"""
        # Pattern: COPY copybook-name.
        # Handle: COPY copybook-name IN library.
        match = re.search(r'COPY\s+([A-Za-z0-9\-_]+)', line, re.IGNORECASE)
        if match:
            return match.group(1)
        return None
    
    def _is_program_copybook(self, content: str) -> bool:
        """
        Check if copybook contains a full program structure instead of just data definitions.
        Also detects "mixed" copybooks that contain procedure paragraphs alongside data.
        
        Args:
            content: Copybook content
            
        Returns:
            True if copybook contains program structure or procedure code
        """
        import re
        lines = content.split('\n')
        for line in lines[:10]:  # Check first 10 lines
            line_upper = line.strip().upper()
            if ('IDENTIFICATION DIVISION' in line_upper or 
                'PROGRAM-ID' in line_upper or
                'ID DIVISION' in line_upper):
                return True
        
        # Also detect copybooks with procedure paragraphs mixed in
        # These have paragraph-name lines (word followed by period at start of Area A)
        has_data = False
        has_procedure = False
        for line in lines:
            stripped = line.strip().upper()
            if not stripped or stripped.startswith('*'):
                continue
            # Data definition: starts with level number
            if re.match(r'^\d{1,2}\s+', stripped):
                has_data = True
            # Procedure paragraph: word(s) followed by period, in Area A (col 8-11)
            # e.g., "CONNECT-TO-DB2." or "DB2-ERROR-ROUTINE."
            if len(line) > 7 and line[6] == ' ' and line[7] != ' ':
                if re.match(r'^[A-Z][A-Z0-9\-]+\.\s*$', stripped):
                    has_procedure = True
            # Procedure statements inside copybook
            if any(kw in stripped for kw in ['PERFORM ', 'IF ', 'MOVE ', 'CALL ', 'EVALUATE ', 'GOBACK', 'STOP RUN']):
                if not stripped.startswith('88 '):  # Not a condition name
                    has_procedure = True
        
        return has_data and has_procedure
    
    def _handle_program_copybook(self, copybook_name: str, content: str, current_section: str) -> str:
        """
        Handle copybooks that contain full program structures or mixed
        data/procedure content.

        Strategy for mixed copybooks (data + procedure paragraphs):
        1. Extract data definitions (level numbers) → include normally
        2. Filter out DIVISION headers and PROGRAM-ID (they break parsing)
        3. Extract procedure paragraphs → comment out with markers
        """
        import re
        lines = content.split('\n')

        # Division/section headers that should be filtered out
        division_keywords = [
            'IDENTIFICATION DIVISION', 'ID DIVISION', 'PROGRAM-ID',
            'ENVIRONMENT DIVISION', 'DATA DIVISION', 'PROCEDURE DIVISION',
            'INPUT-OUTPUT SECTION', 'FILE-CONTROL', 'FILE SECTION',
            'WORKING-STORAGE SECTION', 'LINKAGE SECTION',
            'CONFIGURATION SECTION', 'SOURCE-COMPUTER', 'OBJECT-COMPUTER'
        ]

        # Environment/file-control keywords (not data definitions)
        env_keywords = [
            'SELECT ', 'ASSIGN ', 'ORGANIZATION ', 'ACCESS ',
            'RECORD KEY', 'FILE STATUS', 'ALTERNATE RECORD'
        ]

        data_lines = []
        procedure_lines = []
        in_procedure = False
        in_env_section = False  # Track if we're in environment/file-control area

        for line in lines:
            stripped = line.strip().upper()

            # Skip empty lines and comments
            if not stripped or stripped.startswith('*'):
                if in_procedure or in_env_section:
                    procedure_lines.append(f"      *> [PROC] {line.strip()}" if line.strip() else line)
                else:
                    data_lines.append(line)
                continue

            # Filter out division/section headers
            if any(kw in stripped for kw in division_keywords):
                procedure_lines.append(f"      *> [PROC] {line.strip()}")
                # Track if entering environment-related sections
                if any(kw in stripped for kw in ['ENVIRONMENT DIVISION', 'INPUT-OUTPUT SECTION', 'FILE-CONTROL']):
                    in_env_section = True
                elif any(kw in stripped for kw in ['DATA DIVISION', 'WORKING-STORAGE SECTION', 'FILE SECTION', 'LINKAGE SECTION']):
                    in_env_section = False
                elif 'PROCEDURE DIVISION' in stripped:
                    in_env_section = False
                    in_procedure = True
                continue

            # Filter out environment/file-control statements
            if in_env_section or any(stripped.startswith(kw) for kw in env_keywords):
                if not re.match(r'^\d{1,2}\s+', stripped):  # Not a data definition
                    procedure_lines.append(f"      *> [PROC] {line.strip()}")
                    continue

            # Detect transition from data to procedure
            if not in_procedure:
                if re.match(r'^[A-Z][A-Z0-9\-]+\.\s*$', stripped) and not re.match(r'^\d', stripped):
                    in_procedure = True
                    procedure_lines.append(line)
                    continue
                if any(stripped.startswith(kw) for kw in ['IF ', 'MOVE ', 'PERFORM ', 'CALL ', 'EVALUATE ', 'DISPLAY ', 'GOBACK', 'STOP RUN']):
                    in_procedure = True
                    procedure_lines.append(line)
                    continue
                if stripped.startswith('COPY ') and not stripped.startswith('COPY-'):
                    procedure_lines.append(f"      *> [PROC] {line.strip()}")
                    continue

            if in_procedure:
                procedure_lines.append(line)
            else:
                data_lines.append(line)

        # Build output
        result_parts = []

        if data_lines:
            # Strip only trailing whitespace, preserve leading indentation
            data_content = '\n'.join(data_lines).rstrip()
            # Remove leading blank lines only
            while data_content.startswith('\n'):
                data_content = data_content[1:]
            if data_content:
                result_parts.append(data_content)

        if procedure_lines:
            result_parts.append(f"      *> COPYBOOK-PROCEDURE-START: {copybook_name}")
            result_parts.append(f"      *> Program copybook {copybook_name} - non-data content commented out.")
            for line in procedure_lines:
                if line.strip():
                    if line.strip().startswith('*>'):
                        result_parts.append(f"      {line.strip()}")
                    else:
                        result_parts.append(f"      *> [PROC] {line.strip()}")
                else:
                    result_parts.append(line)
            result_parts.append(f"      *> COPYBOOK-PROCEDURE-END: {copybook_name}")

        return '\n'.join(result_parts) if result_parts else f"      *> EMPTY COPYBOOK: {copybook_name}"
        
    def _load_copybook(self, copybook_name: str, source_file: str = None, current_section: str = "UNKNOWN") -> Optional[str]:
        """
        Load copybook content from file system with section-aware circular detection
        
        Args:
            copybook_name: Name of copybook (without extension)
            source_file: Source file path for relative resolution
            current_section: Current COBOL section (for circular detection)
            
        Returns:
            Copybook content or None if not found
        """
        # Section-aware circular include prevention
        section_key = f"{current_section}:{copybook_name}"
        if current_section not in self.processed_copybooks:
            self.processed_copybooks[current_section] = set()
        
        if copybook_name in self.processed_copybooks[current_section]:
            return f"      *> CIRCULAR INCLUDE: {copybook_name} in {current_section}"
        
        self.processed_copybooks[current_section].add(copybook_name)
        
        # Try different extensions - prioritize .cpy over .cbl
        extensions = ['.cpy', '.CPY', '.copy', '.COPY', '.cbl', '.cob', '.CBL', '.COB', '']
        
        # Get dynamic search paths
        search_paths = self._discover_copybook_paths(source_file)
        
        # Search for copybook - try .cpy in ALL paths first, then .cbl
        # This prevents loading a .cbl program file when a .cpy copybook exists
        for ext in extensions:
            for search_path in search_paths:
                copybook_file = search_path / f"{copybook_name}{ext}"
                if copybook_file.exists():
                    # Skip if this is the source file itself
                    if source_file and str(copybook_file.resolve()) == str(Path(source_file).resolve()):
                        continue
                    try:
                        resolved = str(copybook_file.resolve())
                        # Use file content cache to avoid redundant disk reads
                        if resolved in self._copybook_file_cache:
                            content = self._copybook_file_cache[resolved]
                        else:
                            with open(copybook_file, 'r', encoding='utf-8', errors='ignore') as f:
                                content = f.read()
                            self._copybook_file_cache[resolved] = content
                            
                        # ENGINE-LEVEL FIX: Normalize copybook content BEFORE preprocessing
                        # This must happen before _preprocess_cobol_lines() removes comments
                        content = self._normalize_copybook_content(content)
                        
                        # Check if this is a program-type or mixed copybook
                        if self._is_program_copybook(content):
                            processed_content = self._handle_program_copybook(copybook_name, content, current_section)
                            # Remove from processed set after handling
                            self.processed_copybooks[current_section].discard(copybook_name)
                            return processed_content
                        
                        # Recursively preprocess the copybook (normal data copybook)
                        processed_content = self.preprocess(content, str(copybook_file))
                        
                        # Remove from processed set after successful processing
                        self.processed_copybooks[current_section].discard(copybook_name)
                        return processed_content
                    except Exception as e:
                        print(f"Error reading copybook {copybook_file}: {e}")
                        continue
        
        # RCA 2.1/2.3: BMS fallback - if .cpy not found, try .bms and generate copybook
        try:
            from services.bms_to_copybook import bms_to_copybook_content
            for search_path in search_paths:
                bms_file = search_path / f"{copybook_name}.bms"
                if bms_file.exists():
                    content = bms_to_copybook_content(bms_file)
                    if content:
                        content = self._normalize_copybook_content(content)
                        self.processed_copybooks[current_section].discard(copybook_name)
                        return content
        except ImportError:
            pass
        except Exception as e:
            print(f"BMS copybook generation failed for {copybook_name}: {e}")

        # Remove from processed set if not found
        self.processed_copybooks[current_section].discard(copybook_name)
        
        # Distinguish IBM system copybooks from genuinely missing application copybooks
        upper_name = copybook_name.upper()
        if upper_name in self.IBM_SYSTEM_COPYBOOKS:
            # Expected — these are IBM-provided system libraries, not shipped with app source
            pass  # Silently skip; stub comment is inserted by caller
        else:
            print(f"Warning: Copybook '{copybook_name}' not found in any of {len(search_paths)} search paths")
        
        return None
    
    def _normalize_copybook_content(self, content: str) -> str:
        """
        ENGINE-LEVEL FIX: Normalize copybook content to fix comment formatting.

        This is called for EVERY copybook loaded, regardless of repository.
        This makes the fix permanent and works for all future COBOL repositories.

        Fixes:
        1. Comments with * but not *> format (e.g., "      *" → "      *>")
        2. Handles varying indentation (6 or 7 spaces before *)
        3. Ensures proper COBOL comment formatting

        Args:
            content: Raw copybook content

        Returns:
            Normalized copybook content with proper COBOL comment formatting
        """
        import re
        lines = content.split('\n')
        result = []

        for line in lines:
            if not line.strip():
                result.append(line)
                continue

            # Check if line is a comment line with * in column 7 (index 6)
            # Standard COBOL: 6 spaces + *
            if len(line) >= 7 and line[6] == '*' and (len(line) < 8 or line[7] != '>'):
                content_part = line[7:].lstrip() if len(line) > 7 else ""
                result.append('      *> ' + content_part)
            # Also handle lines with * in column 8 (index 7) — some copybooks use 7 spaces
            elif len(line) >= 8 and line[:7].strip() == '' and line[7] == '*' and (len(line) < 9 or line[8] != '>'):
                content_part = line[8:].lstrip() if len(line) > 8 else ""
                result.append('      *> ' + content_part)
            # Handle comment lines that start with * in column 1-6 (non-standard but seen in practice)
            elif re.match(r'^\s{0,5}\*[^>]', line) or re.match(r'^\s{0,5}\*$', line):
                # Extract content after the first *
                star_pos = line.index('*')
                content_part = line[star_pos+1:].lstrip() if len(line) > star_pos+1 else ""
                result.append('      *> ' + content_part)
            else:
                result.append(line)

        return '\n'.join(result)
    
    def _handle_exec_sql(self, cobol_code: str) -> str:
        """
        Handle EXEC SQL blocks by replacing them with COBOL CONTINUE statements.
        This preserves program structure while removing SQL syntax that ANTLR can't parse.
        
        CONTINUE is used instead of DISPLAY because:
        - CONTINUE is a no-op (semantically neutral)
        - Valid in most executable contexts
        - Doesn't introduce fake I/O operations
        - Cleaner for control-flow analysis
        
        Args:
            cobol_code: Original COBOL code with EXEC SQL blocks
            
        Returns:
            COBOL code with EXEC SQL blocks replaced with valid COBOL
        """
        lines = cobol_code.split('\n')
        result = []
        in_exec_block = False
        exec_block_lines = []
        exec_block_type = None
        
        # Track which division we're in to avoid invalid DISPLAY statements
        in_data_division = False
        in_procedure_division = False
        
        for line in lines:
            stripped = line.strip().upper()
            
            # Track divisions
            if 'DATA DIVISION' in stripped:
                in_data_division = True
                in_procedure_division = False
            elif 'PROCEDURE DIVISION' in stripped:
                in_data_division = False
                in_procedure_division = True
            elif any(d in stripped for d in ['IDENTIFICATION DIVISION', 'ID DIVISION', 'ENVIRONMENT DIVISION']):
                in_data_division = False
                in_procedure_division = False
            
            # Check if starting an EXEC block
            if 'EXEC SQLIMS' in stripped:
                in_exec_block = True
                exec_block_type = 'SQLIMS'
                exec_block_lines = [line]
                
                if 'END-EXEC' in stripped:
                    indent = len(line) - len(line.lstrip())
                    comment_line = ' ' * indent + '*> [SQLIMS] ' + line.strip()
                    result.append(comment_line)
                    if in_procedure_division:
                        suffix = "." if line.strip().endswith(".") else ""
                        result.append(' ' * indent + 'CONTINUE' + suffix)
                    in_exec_block = False
                    exec_block_lines = []
                continue
            
            if 'EXEC SQL' in stripped:
                in_exec_block = True
                exec_block_type = 'SQL'
                exec_block_lines = [line]
                
                # Check if it's a single-line EXEC (has END-EXEC on same line)
                if 'END-EXEC' in stripped:
                    # Single line EXEC - replace with comment
                    indent = len(line) - len(line.lstrip())
                    comment_line = ' ' * indent + '*> [SQL] ' + line.strip()
                    result.append(comment_line)
                    
                    # Only add placeholder CONTINUE if in PROCEDURE DIVISION
                    # Skip for DECLARE blocks which are usually in DATA DIVISION
                    # Note: INCLUDE SQLCA is now allowed to generate placeholders
                    if in_procedure_division and not any(token in stripped for token in [
                        'BEGIN DECLARE SECTION',
                        'END DECLARE SECTION'
                    ]):
                        # Add CONTINUE placeholder to allow SQL extractor to map this statement
                        # Preserve period from original END-EXEC
                        suffix = "." if line.strip().endswith(".") else ""
                        result.append(' ' * indent + 'CONTINUE' + suffix)
                    in_exec_block = False
                    exec_block_lines = []
                continue
            
            if 'EXEC CICS' in stripped:
                in_exec_block = True
                exec_block_type = 'CICS'
                exec_block_lines = [line]
                
                if 'END-EXEC' in stripped:
                    indent = len(line) - len(line.lstrip())
                    comment_line = ' ' * indent + '*> [CICS] ' + line.strip()
                    result.append(comment_line)
                    
                    # Only add placeholder CONTINUE if in PROCEDURE DIVISION
                    if in_procedure_division:
                        # Add CONTINUE placeholder to allow SQL/CICS extractor to map this statement
                        # Preserve period from original END-EXEC
                        suffix = "." if line.strip().endswith(".") else ""
                        result.append(' ' * indent + 'CONTINUE' + suffix)
                    in_exec_block = False
                    exec_block_lines = []
                continue
            
            # Generic EXEC handler: EXEC DLI, EXEC SQLIMS, EXEC MQ, etc.
            # Catches any EXEC <type> ... END-EXEC block not already handled above
            if re.match(r'EXEC\s+', stripped):
                exec_type_match = re.match(r'EXEC\s+(\S+)', stripped)
                exec_block_type = exec_type_match.group(1) if exec_type_match else 'UNKNOWN'
                in_exec_block = True
                exec_block_lines = [line]
                
                if 'END-EXEC' in stripped:
                    indent = len(line) - len(line.lstrip())
                    result.append(' ' * indent + '*> [' + exec_block_type + '] ' + line.strip())
                    if in_procedure_division:
                        suffix = "." if line.strip().endswith(".") else ""
                        result.append(' ' * indent + 'CONTINUE' + suffix)
                    in_exec_block = False
                    exec_block_lines = []
                continue
            
            # Check if ending an EXEC block
            if in_exec_block:
                exec_block_lines.append(line)
                if 'END-EXEC' in stripped:
                    # Replace the entire EXEC block with comments
                    # This preserves COBOL structure for parsing
                    first_line = exec_block_lines[0]
                    indent = len(first_line) - len(first_line.lstrip())
                    
                    # Add comment block preserving the SQL/CICS code
                    # First, stitch continuation lines together
                    stitched_lines = []
                    pending_content = None
                    
                    for exec_line in exec_block_lines:
                        # IMPORTANT: Skip COBOL comment lines (Column 7 = '*')
                        # This prevents COBOL comments from polluting SQL output
                        if len(exec_line) > 6 and exec_line[6] == '*':
                            continue
                        
                        # Check for continuation line (Column 7 = '-')
                        is_continuation = len(exec_line) > 6 and exec_line[6] == '-'
                        
                        # Extract content from Area B only (cols 7+), stripping sequence numbers (cols 1-6)
                        # This ensures SQL output doesn't contain COBOL sequence numbers
                        if len(exec_line) > 7:
                            line_content = exec_line[7:].strip()  # Skip cols 1-6 (seq) and col 7 (indicator)
                        else:
                            line_content = exec_line.strip()
                        
                        # Handle continuation: stitch to pending content
                        if is_continuation and pending_content is not None:
                            # Remove leading quote from continuation if present (string split)
                            if line_content.startswith("'"):
                                line_content = line_content[1:]
                            elif line_content.startswith('"'):
                                line_content = line_content[1:]
                            
                            # Remove trailing hyphen from pending (string split artifact)
                            pending_stripped = pending_content.rstrip()
                            if pending_stripped.endswith('-'):
                                pending_stripped = pending_stripped[:-1]
                            # Also remove trailing quote if present (quote before hyphen)
                            if pending_stripped.endswith("'") or pending_stripped.endswith('"'):
                                pending_stripped = pending_stripped[:-1]
                            
                            # Stitch together
                            pending_content = pending_stripped + line_content
                        else:
                            # Flush pending content
                            if pending_content is not None:
                                stitched_lines.append(pending_content)
                            pending_content = line_content
                    
                    # Flush remaining pending content
                    if pending_content is not None:
                        stitched_lines.append(pending_content)
                    
                    # Now process stitched lines
                    for line_content in stitched_lines:
                        # Strip SQL line comments (--) IMMEDIATELY while line boundaries exist
                        # Per manager: "You must fix it where the file is read"
                        if '--' in line_content:
                            line_content = line_content.split('--')[0].strip()
                        
                        # Only add non-empty content
                        if line_content:
                            result.append(' ' * indent + '*> [' + exec_block_type + '] ' + line_content)
                    
                    # Only add a placeholder CONTINUE statement if in PROCEDURE DIVISION
                    # This maintains structure without breaking DATA DIVISION syntax
                    if in_procedure_division:
                        last_line = exec_block_lines[-1] if exec_block_lines else ""
                        # Preserve period from original END-EXEC
                        suffix = "." if last_line.strip().endswith(".") else ""
                        result.append(' ' * indent + 'CONTINUE' + suffix)
                    
                    in_exec_block = False
                    exec_block_lines = []
                    exec_block_type = None
                continue
            
            # Regular line - keep as is
            result.append(line)
        
        return '\n'.join(result)
    
    def preprocess_file(self, input_file: str, output_file: str = None) -> str:
        """
        Preprocess a COBOL file
        
        Args:
            input_file: Path to input COBOL file
            output_file: Optional path to save preprocessed output
            
        Returns:
            Preprocessed COBOL code
            
        Note:
            Warnings are collected in self.warnings. Use get_warnings() to retrieve them.
        """
        # Reset state for each file
        self.processed_copybooks = {}
        self.warnings = []
        
        with open(input_file, 'r', encoding='utf-8', errors='replace') as f:
            cobol_code = f.read()
        
        preprocessed = self.preprocess(cobol_code, input_file)
        
        if output_file:
            with open(output_file, 'w') as f:
                f.write(preprocessed)
        
        return preprocessed


# Example usage
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python cobol_preprocessor.py <input_file> [output_file]")
        print("\nExample:")
        print("  python cobol_preprocessor.py samples/division-service.cbl")
        print("  python cobol_preprocessor.py samples/division-service.cbl output.cbl")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    
    # Initialize preprocessor with copybook paths
    preprocessor = CobolPreprocessor(
        copybook_paths=[
            'copybooks',
            'cobol-enterprise-math/copybooks',
            '../cobol-enterprise-math/copybooks'
        ]
    )
    
    # Preprocess file
    result = preprocessor.preprocess_file(input_file, output_file)
    
    if output_file:
        print(f"✓ Preprocessed {input_file} → {output_file}")
    else:
        print("="*70)
        print("PREPROCESSED OUTPUT:")
        print("="*70)
        print(result)
