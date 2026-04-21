"""
ANTLR ProLeap Parser Wrapper
Wraps the ANTLR ProLeap COBOL parser to implement BaseCobolParser interface
"""
import re
import tempfile
import sys
from typing import Dict, Any, Optional, List
from pathlib import Path

# Add ANTLR generated parser to path
ANTLR_GENERATED_PATH = Path(__file__).parent / "Antler-proleap_parser" / "parsers" / "antlr" / "generated"
sys.path.insert(0, str(ANTLR_GENERATED_PATH))

# Add ANTLR tools to path
ANTLR_TOOLS_PATH = Path(__file__).parent / "Antler-proleap_parser" / "tools"
sys.path.insert(0, str(ANTLR_TOOLS_PATH))

from parsers.base_parser import BaseCobolParser
from utils.system_logging import SystemLogger

logger = SystemLogger("parsers.antlr_proleap_parser_wrapper")


class AntlrProleapParserWrapper(BaseCobolParser):
    """Wrapper for ANTLR ProLeap COBOL parser"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize ANTLR ProLeap parser wrapper
        
        Args:
            config: Parser configuration dictionary
        """
        super().__init__(config)
        
        # Import ANTLR components
        try:
            from antlr4 import InputStream, CommonTokenStream
            from antlr4.error.ErrorListener import ErrorListener
            from CobolLexer import CobolLexer
            from CobolParser import CobolParser
            # Don't import CobolPreprocessor here - import it when needed
            
            self.InputStream = InputStream
            self.CommonTokenStream = CommonTokenStream
            self.ErrorListener = ErrorListener
            self.CobolLexer = CobolLexer
            self.CobolParser = CobolParser
            
            self._antlr_available = True
            logger.info(f"✅ Initialized ANTLR ProLeap parser: {self.name}")
            
        except ImportError as e:
            self._antlr_available = False
            logger.error(f"❌ Failed to import ANTLR components: {e}")
            logger.error(f"   ANTLR generated path: {ANTLR_GENERATED_PATH}")
            logger.error(f"   ANTLR tools path: {ANTLR_TOOLS_PATH}")
    
    def parse_cobol_file(
        self,
        cobol_file_path: str,
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL file using ANTLR ProLeap parser
        
        Args:
            cobol_file_path: Path to COBOL source file
            source_format: COBOL source format (FIXED, VARIABLE, TANDEM)
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        if not self._antlr_available:
            return {
                "success": False,
                "ast": None,
                "metadata": {
                    "parsed_successfully": False,
                    "error": "ANTLR ProLeap parser dependencies not available",
                    "parser": "antlr_proleap",
                    "parser_name": self.name,
                    "source_file": cobol_file_path
                }
            }
        
        logger.info(f"🔧 Parsing with ANTLR ProLeap: {cobol_file_path}")
        
        try:
            import time as _time
            _t_total_start = _time.perf_counter()
            
            # Step 1: Read COBOL file with smart encoding detection
            # Mainframe COBOL files may arrive in various encodings (EBCDIC,
            # cp1252, latin-1, utf-8).  We read as raw bytes first, attempt
            # UTF-8, then fall back to latin-1 (which never fails), and
            # finally sanitize any non-ASCII characters since valid COBOL
            # source is strictly 7-bit ASCII.
            raw_bytes = Path(cobol_file_path).read_bytes()
            original_size = len(raw_bytes)
            logger.info(f"   Original file size: {original_size} bytes")
            
            # Try UTF-8 first (handles ASCII and properly-converted files)
            try:
                cobol_code = raw_bytes.decode('utf-8')
            except UnicodeDecodeError:
                # Fall back to latin-1 which maps every byte 0x00-0xFF
                cobol_code = raw_bytes.decode('latin-1')
                logger.info(f"   ⚠️ File is not valid UTF-8 — decoded as latin-1")
            
            # Sanitize non-ASCII characters (EBCDIC artifacts, BOM, etc.)
            # COBOL source is 7-bit ASCII; anything outside that range is
            # a transfer artifact that will cause ANTLR token recognition errors.
            sanitized_code, num_replaced = re.subn(r'[^\x0A\x0D\x20-\x7E\x09]', ' ', cobol_code)
            if num_replaced > 0:
                logger.info(f"   🧹 Sanitized {num_replaced} non-ASCII character(s) (EBCDIC/encoding artifacts)")
                cobol_code = sanitized_code
            
            # Step 2: Preprocess (expand COPY statements)
            # Import preprocessor module (cached after first load)
            if not hasattr(self, '_CobolPreprocessor'):
                import importlib.util
                antlr_tools_path = Path(__file__).parent / "Antler-proleap_parser" / "tools"
                preprocessor_path = antlr_tools_path / "cobol_preprocessor.py"
                
                spec = importlib.util.spec_from_file_location("antlr_cobol_preprocessor", preprocessor_path)
                preprocessor_module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(preprocessor_module)
                self._CobolPreprocessor = preprocessor_module.CobolPreprocessor
            
            CobolPreprocessor = self._CobolPreprocessor
            # Use improved preprocessor with dynamic path discovery
            preprocessor = CobolPreprocessor()
            
            _t_preprocess_start = _time.perf_counter()
            expanded_code = preprocessor.preprocess(cobol_code, cobol_file_path)
            _t_preprocess_elapsed = _time.perf_counter() - _t_preprocess_start
            expanded_size = len(expanded_code)
            logger.info(f"   Expanded file size: {expanded_size} bytes (+-{expanded_size - original_size})")
            logger.info(f"   ⏱ Preprocess time: {_t_preprocess_elapsed:.2f}s")
            
            # Safety-net: strip trailing sequence numbers from expanded output
            # The preprocessor detects and strips them in _preprocess_cobol_lines(),
            # but subsequent transforms (COPY expansion, EXEC SQL handling, comment
            # normalization) can re-introduce lines > 72 chars that carry residual
            # sequence numbers from the original source.  This final pass guarantees
            # no trailing seq numbers reach ANTLR.
            has_trailing_seq = getattr(preprocessor, '_detected_trailing_seq', False)
            if not has_trailing_seq and hasattr(preprocessor, '_has_trailing_sequence_numbers'):
                raw_lines = cobol_code.split('\n')
                has_trailing_seq = preprocessor._has_trailing_sequence_numbers(raw_lines)
            
            if has_trailing_seq:
                logger.info(f"   📐 Detected trailing sequence numbers (cols 73-80) — applying safety-net strip")
                exp_lines = expanded_code.split('\n')
                sanitized = []
                for exp_line in exp_lines:
                    stripped_exp = exp_line.rstrip()
                    # Only truncate lines that actually extend beyond col 72
                    # and are NOT ProLeap-style comments (*>) which can be any length
                    if len(stripped_exp) > 72:
                        # Check if this is a comment line (col 7 = * or entire line is *> comment)
                        is_comment = False
                        if len(stripped_exp) > 6 and stripped_exp[6] in ('*', '/'):
                            is_comment = True
                        if stripped_exp.lstrip().startswith('*>'):
                            is_comment = True
                        if not is_comment:
                            exp_line = stripped_exp[:72]
                    sanitized.append(exp_line)
                expanded_code = '\n'.join(sanitized)
                expanded_size = len(expanded_code)
            
            # Save preprocessed file for SQL extraction (NEW!)
            if output_path:
                output_path_obj = Path(output_path)
                preprocessed_dir = output_path_obj.parent.parent / "preprocessed"
                preprocessed_dir.mkdir(parents=True, exist_ok=True)
                preprocessed_file = preprocessed_dir / f"{Path(cobol_file_path).stem}_preprocessed.cbl"
                
                try:
                    with open(preprocessed_file, 'w', encoding='utf-8') as f:
                        f.write(expanded_code)
                    logger.info(f"   ✓ Saved preprocessed file: {preprocessed_file}")
                except Exception as e:
                    logger.warning(f"   Failed to save preprocessed file: {e}")
            
            # Step 3: Parse with ANTLR
            _t_lex_start = _time.perf_counter()
            input_stream = self.InputStream(expanded_code)
            lexer = self.CobolLexer(input_stream)
            
            # Create error listener
            error_listener = self._create_error_listener()
            lexer.removeErrorListeners()
            lexer.addErrorListener(error_listener)
            
            token_stream = self.CommonTokenStream(lexer)
            
            # Rewrite TO → THRU in VALUE range contexts at the token level.
            # The ProLeap grammar's dataValueIntervalTo rule only accepts
            # THROUGH (489) and THRU (490), not TO (495).  Standard COBOL
            # allows all three as synonyms in VALUE x TO/THRU/THROUGH y.
            # We fix this by rewriting TO tokens that appear between two
            # literals inside a VALUE clause.
            token_stream.fill()
            TO_TOKEN = 495
            THRU_TOKEN = 490
            VALUE_TOKENS = {513, 514}  # VALUE, VALUES
            tokens = token_stream.tokens
            for i, tok in enumerate(tokens):
                if tok.type == TO_TOKEN and i >= 2:
                    # Walk backwards to find if we're inside a VALUE clause
                    # by checking if a VALUE/VALUES token precedes this TO
                    # (with only literals/identifiers/IS between them)
                    j = i - 1
                    in_value_context = False
                    while j >= 0:
                        prev_type = tokens[j].type
                        if prev_type in VALUE_TOKENS:
                            in_value_context = True
                            break
                        # Skip literals, identifiers, IS, commas, THRU/THROUGH
                        # (these can appear between VALUE and TO in multi-range)
                        if prev_type in (561, 562, 563, 557, 558, 259, 535, 489, 490, 21):
                            # INTEGERLITERAL, NUMERICLITERAL, IDENTIFIER,
                            # NONNUMERICLITERAL, DBCSLITERAL, IS, COMMACHAR,
                            # THROUGH, THRU, ARE
                            j -= 1
                            continue
                        break  # Hit something else — not in VALUE context
                    if in_value_context:
                        tok.type = THRU_TOKEN
            
            parser = self.CobolParser(token_stream)
            parser.removeErrorListeners()
            parser.addErrorListener(error_listener)
            
            # Parse
            parse_tree = parser.startRule()
            _t_parse_elapsed = _time.perf_counter() - _t_lex_start
            logger.info(f"   ⏱ ANTLR lex+parse time: {_t_parse_elapsed:.2f}s")
            
            # Step 4: Convert to AST dictionary
            error_categories = self._categorize_errors(error_listener.errors) if error_listener.errors else {}
            
            if len(error_listener.errors) == 0:
                _t_ast_start = _time.perf_counter()
                ast = self._convert_parse_tree_to_ast(parse_tree, expanded_code)
                _t_ast_elapsed = _time.perf_counter() - _t_ast_start
                _t_total_elapsed = _time.perf_counter() - _t_total_start
                
                logger.info(f"   ✅ Parse SUCCESS!")
                logger.info(f"   ⏱ AST conversion time: {_t_ast_elapsed:.2f}s")
                logger.info(f"   ⏱ TOTAL parse_cobol_file: {_t_total_elapsed:.2f}s (preprocess={_t_preprocess_elapsed:.2f}s, lex+parse={_t_parse_elapsed:.2f}s, ast_conv={_t_ast_elapsed:.2f}s)")
                logger.info(f"   Parse tree: {parse_tree.__class__.__name__}")
                logger.info(f"   Children: {parse_tree.getChildCount()}")
                logger.info(f"   AST will be processed by dedicated ANTLR IR builder")
                
                return {
                    "success": True,
                    "ast": ast,
                    "metadata": {
                        "parsed_successfully": True,
                        "parser": "antlr_proleap",
                        "parser_type": "antlr",  # Explicit: for routing decisions
                        "parser_name": self.name,
                        "ast_format": "snake_case",  # ANTLR uses snake_case node names
                        "ir_builder_type": "antlr",  # Explicit: use AntlrIrBuilder
                        "source_file": cobol_file_path,
                        "original_size": original_size,
                        "expanded_size": expanded_size,
                        "expansion_bytes": expanded_size - original_size,
                        "uses_dedicated_ir_builder": True
                    }
                }
            elif self._are_errors_recoverable(error_categories) and parse_tree.getChildCount() > 0:
                # Attempt partial AST recovery for recoverable errors
                # ANTLR has built-in error recovery — the parse tree is often usable
                logger.warning(f"   ⚠️ Parse completed with {len(error_listener.errors)} recoverable errors — building partial AST")
                for err in error_listener.errors[:3]:
                    logger.warning(f"      Line {err['line']}:{err['column']} - {err['message']}")
                
                _t_ast_start = _time.perf_counter()
                ast = self._convert_parse_tree_to_ast(parse_tree, expanded_code)
                _t_ast_elapsed = _time.perf_counter() - _t_ast_start
                _t_total_elapsed = _time.perf_counter() - _t_total_start
                logger.info(f"   ⏱ AST conversion time: {_t_ast_elapsed:.2f}s")
                logger.info(f"   ⏱ TOTAL parse_cobol_file: {_t_total_elapsed:.2f}s (partial parse)")
                
                return {
                    "success": True,
                    "ast": ast,
                    "metadata": {
                        "parsed_successfully": True,
                        "partial_parse": True,
                        "parse_errors": len(error_listener.errors),
                        "error_categories": error_categories,
                        "parser": "antlr_proleap",
                        "parser_type": "antlr",
                        "parser_name": self.name,
                        "ast_format": "snake_case",
                        "ir_builder_type": "antlr",
                        "source_file": cobol_file_path,
                        "original_size": original_size,
                        "expanded_size": expanded_size,
                        "expansion_bytes": expanded_size - original_size,
                        "uses_dedicated_ir_builder": True
                    }
                }
            else:
                logger.error(f"   ❌ Parse FAILED with {len(error_listener.errors)} errors")
                logger.error(f"   📊 Error categories: {error_categories}")
                
                for err in error_listener.errors[:3]:
                    logger.error(f"      Line {err['line']}:{err['column']} - {err['message']}")
                
                return {
                    "success": False,
                    "ast": None,
                    "metadata": {
                        "parsed_successfully": False,
                        "error": f"Parse failed with {len(error_listener.errors)} errors",
                        "errors": error_listener.errors[:10],
                        "error_categories": error_categories,
                        "recoverable": False,
                        "parser": "antlr_proleap",
                        "parser_name": self.name,
                        "source_file": cobol_file_path
                    }
                }
                
        except Exception as e:
            logger.error(f"   ❌ Exception during parsing: {e}", exc_info=True)
            return {
                "success": False,
                "ast": None,
                "metadata": {
                    "parsed_successfully": False,
                    "error": str(e),
                    "parser": "antlr_proleap",
                    "parser_name": self.name,
                    "source_file": cobol_file_path
                }
            }
    
    def _categorize_errors(self, errors: List[Dict]) -> Dict[str, int]:
        """Categorize parsing errors for better handling"""
        categories = {
            "missing_periods": 0,
            "db2_statements": 0,
            "complex_control_flow": 0,
            "copybook_issues": 0,
            "extraneous_input": 0,
            "syntax_errors": 0,
            "other": 0
        }
        
        for error in errors:
            message = error.get('message', '').lower()
            
            if 'missing dot_fs' in message or 'expecting dot_fs' in message:
                categories["missing_periods"] += 1
            elif 'connect-to-db2' in message or 'db2' in message:
                categories["db2_statements"] += 1
            elif 'exit perform' in message or 'end-if' in message or 'end-read' in message:
                categories["complex_control_flow"] += 1
            elif 'copy' in message or 'copybook' in message:
                categories["copybook_issues"] += 1
            elif 'extraneous input' in message:
                categories["extraneous_input"] += 1
            elif 'mismatched input' in message or 'no viable alternative' in message:
                categories["syntax_errors"] += 1
            else:
                categories["other"] += 1
        
        return categories
    
    def _are_errors_recoverable(self, error_categories: Dict[str, int]) -> bool:
        """Determine if parsing errors are potentially recoverable"""
        total_errors = sum(error_categories.values())
        if total_errors == 0:
            return True
        
        # These error types are recoverable — ANTLR error recovery typically
        # produces a usable parse tree even with these issues
        recoverable_errors = (
            error_categories.get("missing_periods", 0) +
            error_categories.get("db2_statements", 0) +
            error_categories.get("extraneous_input", 0) +
            error_categories.get("complex_control_flow", 0)
        )
        
        # Recoverable if few errors overall or most errors are recoverable types
        if total_errors <= 10:
            return True
        return recoverable_errors >= (total_errors * 0.5)
    
    def parse_cobol_code(
        self,
        cobol_code: str,
        file_name: str = "temp.cob",
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL code string using ANTLR ProLeap parser
        
        Args:
            cobol_code: COBOL source code as string
            file_name: Temporary file name
            source_format: COBOL source format
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        logger.info(f"🔧 Parsing COBOL code with ANTLR ProLeap: {file_name}")
        
        # Create temporary file and parse it
        with tempfile.NamedTemporaryFile(mode='w', suffix='.cob', delete=False) as temp_file:
            temp_file.write(cobol_code)
            temp_file_path = temp_file.name
        
        try:
            return self.parse_cobol_file(
                cobol_file_path=temp_file_path,
                source_format=source_format,
                output_path=output_path
            )
        finally:
            # Clean up temporary file
            Path(temp_file_path).unlink(missing_ok=True)
    
    def is_available(self) -> bool:
        """
        Check if ANTLR ProLeap parser is available
        
        Returns:
            True if parser is available, False otherwise
        """
        return self._antlr_available
    
    def _create_error_listener(self):
        """Create ANTLR error listener"""
        class DetailedErrorListener(self.ErrorListener):
            def __init__(self):
                super().__init__()
                self.errors = []
            
            def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
                self.errors.append({
                    "line": line,
                    "column": column,
                    "message": msg
                })
        
        return DetailedErrorListener()
    
    def _convert_parse_tree_to_ast(self, parse_tree, source_code: str) -> Dict[str, Any]:
        """
        Convert ANTLR parse tree to AST dictionary format
        Compatible with tree-sitter AST format for IR builder
        
        Performance notes:
        - getText() on non-leaf nodes is O(n) because ANTLR recursively
          concatenates all child text.  For a tree with N nodes this makes
          the whole traversal O(N²).  We only call getText() on leaf/terminal
          nodes (child_count == 0) where it's O(1).
        - _pascal_to_snake results are cached to avoid repeated regex calls.
        
        Args:
            parse_tree: ANTLR parse tree node
            source_code: Original source code (expanded with copybook markers)
            
        Returns:
            AST dictionary with copybook metadata
        """
        # ✅ Extract copybook metadata from source code markers
        copybook_ranges = self._extract_copybook_ranges(source_code)
        
        # Cache for pascal_to_snake conversions (same class names repeat thousands of times)
        snake_cache = {}
        pascal_to_snake = self._pascal_to_snake
        
        def node_to_dict(node):
            """Recursively convert ANTLR node to dictionary"""
            # Get node type
            node_type = node.__class__.__name__
            
            # Remove "Context" suffix if present
            if node_type.endswith("Context"):
                node_type = node_type[:-7]
            
            # Convert to snake_case with caching
            if node_type not in snake_cache:
                snake_cache[node_type] = pascal_to_snake(node_type)
            node_type = snake_cache[node_type]
            
            # Get position info
            if hasattr(node, 'start') and hasattr(node, 'stop'):
                start_tok = node.start
                stop_tok = node.stop
                start_line = start_tok.line if start_tok else 0
                start_col = start_tok.column if start_tok else 0
                stop_line = stop_tok.line if stop_tok else start_line
                stop_col = stop_tok.column if stop_tok else start_col
            else:
                start_line = 0
                start_col = 0
                stop_line = 0
                stop_col = 0
            
            # Only call getText() on leaf nodes (no children).
            # For internal nodes getText() recursively concatenates ALL descendant
            # text which is O(n) per call — making the full traversal O(n²).
            child_count = node.getChildCount() if hasattr(node, 'getChildCount') else 0
            if child_count == 0:
                text = node.getText() if hasattr(node, 'getText') else ""
            else:
                text = ""
            
            result = {
                "type": node_type,
                "startLine": start_line,
                "startColumn": start_col + 1,  # Convert to 1-based
                "endLine": stop_line,
                "endColumn": stop_col + 1,
                "text": text
            }
            
            # ✅ Check if this node is within a copybook range
            copybook_info = self._find_copybook_for_line(start_line, copybook_ranges)
            if copybook_info:
                result["_copybook_source"] = copybook_info["name"]
                result["_copy_statement"] = copybook_info["statement"]
                result["_ownership"] = "EXTERNAL"
            
            # Add children
            if child_count > 0:
                children = []
                for i in range(child_count):
                    child = node.getChild(i)
                    if child is not None:
                        children.append(node_to_dict(child))
                if children:
                    result["children"] = children
            
            return result
        
        return node_to_dict(parse_tree)
    
    def _pascal_to_snake(self, name: str) -> str:
        """Convert PascalCase to snake_case"""
        import re
        # Insert underscore before uppercase letters
        s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', name)
        # Insert underscore before uppercase letters followed by lowercase
        return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()

    def _extract_copybook_ranges(self, source_code: str) -> List[Dict[str, Any]]:
        """
        Extract copybook ranges from preprocessed source code markers
        
        Markers format (using *> ProLeap comment style):
            *> COPYBOOK-START: math-contract
            *> COPY-STATEMENT: COPY math-contract.
            ... copybook content ...
            *> COPYBOOK-END: math-contract
        
        Returns:
            List of copybook ranges with start/end lines and metadata
        """
        import re
        
        ranges = []
        lines = source_code.split('\n')
        current_copybook = None
        
        for line_num, line in enumerate(lines, start=1):
            # Check for COPYBOOK-START marker (supports both *> and * formats)
            start_match = re.search(r'\*>?\s*COPYBOOK-START:\s*(.+)', line)
            if start_match:
                copybook_name = start_match.group(1).strip()
                current_copybook = {
                    "name": copybook_name,
                    "start_line": line_num + 1,  # Content starts on next line
                    "statement": None
                }
                continue
            
            # Check for COPY-STATEMENT marker
            if current_copybook:
                stmt_match = re.search(r'\*>?\s*COPY-STATEMENT:\s*(.+)', line)
                if stmt_match:
                    current_copybook["statement"] = stmt_match.group(1).strip()
                    continue
            
            # Check for COPYBOOK-END marker
            end_match = re.search(r'\*>?\s*COPYBOOK-END:\s*(.+)', line)
            if end_match and current_copybook:
                current_copybook["end_line"] = line_num - 1  # Content ends before this line
                ranges.append(current_copybook)
                current_copybook = None
                continue
        
        return ranges
    
    def _find_copybook_for_line(self, line_num: int, copybook_ranges: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Find which copybook (if any) contains the given line number
        
        Args:
            line_num: Line number to check
            copybook_ranges: List of copybook ranges from _extract_copybook_ranges
            
        Returns:
            Copybook info dict or None
        """
        for copybook in copybook_ranges:
            if copybook["start_line"] <= line_num <= copybook["end_line"]:
                return copybook
        return None
