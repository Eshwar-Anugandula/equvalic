"""
IR Parser — ANTLR AST Traversal for Error-Handler Extraction.

This module extends the IR building pipeline with error-handler awareness.
It walks ANTLR AST statement nodes during the paragraph walk and populates:
  - IRErrorHandler instances on file I/O and arithmetic statements
  - IRSqlContext on EXEC SQL statement nodes (with WHENEVER state tracking)
  - IRCicsContext on EXEC CICS statement nodes (with RESP/RESP2 extraction)

Designed to be called as a post-processing pass on an already-built IRProgram,
or integrated into AntlrIrBuilder's paragraph walk via `parse_error_handlers`.

Usage:
    parser = IRParser()
    parser.enrich_program(ir_program, ast_root)
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ir_schema.models import (
    IRCicsContext,
    IRErrorHandler,
    IRParagraph,
    IRProgram,
    IRSqlContext,
    IRStatement,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ANTLR AST node-type constants for error-handling phrases
# ---------------------------------------------------------------------------
_AT_END_PHRASE = "at_end_phrase"
_NOT_AT_END_PHRASE = "not_at_end_phrase"
_INVALID_KEY_PHRASE = "invalid_key_phrase"
_NOT_INVALID_KEY_PHRASE = "not_invalid_key_phrase"
_ON_SIZE_ERROR_PHRASE = "on_size_error_phrase"
_NOT_ON_SIZE_ERROR_PHRASE = "not_on_size_error_phrase"
_ON_EXCEPTION_PHRASE = "on_exception_phrase"
_NOT_ON_EXCEPTION_PHRASE = "not_on_exception_phrase"
_ON_OVERFLOW_PHRASE = "on_overflow_phrase"
_NOT_ON_OVERFLOW_PHRASE = "not_on_overflow_phrase"


# Mapping from ANTLR phrase node types to IRErrorHandler.handler_type values
_PHRASE_TO_HANDLER_TYPE: Dict[str, str] = {
    _AT_END_PHRASE: "AT_END",
    _NOT_AT_END_PHRASE: "NOT_AT_END",
    _INVALID_KEY_PHRASE: "INVALID_KEY",
    _NOT_INVALID_KEY_PHRASE: "NOT_INVALID_KEY",
    _ON_SIZE_ERROR_PHRASE: "ON_SIZE_ERROR",
    _NOT_ON_SIZE_ERROR_PHRASE: "NOT_ON_SIZE_ERROR",
    _ON_EXCEPTION_PHRASE: "ON_EXCEPTION",
    _NOT_ON_EXCEPTION_PHRASE: "NOT_ON_EXCEPTION",
    _ON_OVERFLOW_PHRASE: "ON_OVERFLOW",
    _NOT_ON_OVERFLOW_PHRASE: "NOT_ON_OVERFLOW",
}

# Statement types that can carry error handlers
_FILE_IO_STMTS = {"read_statement", "write_statement", "rewrite_statement",
                  "delete_statement", "start_statement"}
_ARITHMETIC_STMTS = {"compute_statement", "add_statement", "subtract_statement",
                     "multiply_statement", "divide_statement"}
_CALL_STMTS = {"call_statement"}
_STRING_STMTS = {"string_statement", "unstring_statement"}

# EXEC SQL WHENEVER directive pattern
_WHENEVER_RE = re.compile(
    r"WHENEVER\s+(NOT\s+FOUND|SQLERROR|SQLWARNING)\s+(CONTINUE|GO\s*TO\s+\S+)",
    re.IGNORECASE,
)

# EXEC CICS RESP/RESP2 extraction patterns
_RESP_RE = re.compile(r"\bRESP\s*\(\s*(\S+?)\s*\)", re.IGNORECASE)
_RESP2_RE = re.compile(r"\bRESP2\s*\(\s*(\S+?)\s*\)", re.IGNORECASE)
_CICS_COMMAND_RE = re.compile(r"EXEC\s+CICS\s+(\w+)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Helper: AST node traversal utilities
# ---------------------------------------------------------------------------

def _find_child_by_type(node: Dict[str, Any], node_type: str) -> Optional[Dict[str, Any]]:
    """Find first direct child with the given type."""
    for child in node.get("children", []):
        if child.get("type") == node_type:
            return child
    return None


def _find_children_by_type(node: Dict[str, Any], node_type: str) -> List[Dict[str, Any]]:
    """Find all direct children with the given type."""
    return [c for c in node.get("children", []) if c.get("type") == node_type]


def _find_descendants_by_type(node: Dict[str, Any], node_type: str) -> List[Dict[str, Any]]:
    """Recursively find all descendants with the given type."""
    results = []
    for child in node.get("children", []):
        if child.get("type") == node_type:
            results.append(child)
        results.extend(_find_descendants_by_type(child, node_type))
    return results


def _get_text(node: Optional[Dict[str, Any]]) -> str:
    """Extract text content from an AST node."""
    if node is None:
        return ""
    if "text" in node:
        return node["text"]
    # Concatenate children text
    parts = []
    for child in node.get("children", []):
        parts.append(_get_text(child))
    return " ".join(parts).strip()


# ---------------------------------------------------------------------------
# Core: IRParser
# ---------------------------------------------------------------------------

class IRParser:
    """
    ANTLR AST traversal for error-handler extraction.

    Walks the AST alongside the already-built IR and enriches IR statement
    nodes with structured error-handling information:

    - File I/O statements → IRErrorHandler (AT END, INVALID KEY, etc.)
    - Arithmetic statements → IRErrorHandler (ON SIZE ERROR)
    - EXEC SQL statements → IRSqlContext (WHENEVER state tracking)
    - EXEC CICS statements → IRCicsContext (RESP/RESP2 fields)

    The three WHENEVER directives (NOT FOUND, SQLERROR, SQLWARNING) are
    tracked as mutable state that persists across statements within a
    paragraph, matching COBOL's scoping semantics.
    """

    def __init__(self):
        # WHENEVER state — persists across EXEC SQL statements within a program.
        # Reset per-program via enrich_program().
        self._whenever_not_found: Optional[str] = None
        self._whenever_sqlerror: Optional[str] = None
        self._whenever_sqlwarning: Optional[str] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def enrich_program(
        self,
        ir_program: IRProgram,
        ast_root: Dict[str, Any],
    ) -> IRProgram:
        """
        Enrich an already-built IRProgram with error-handling information
        extracted from the ANTLR AST.

        Args:
            ir_program: The IR program built by AntlrIrBuilder.
            ast_root: The full ANTLR AST root node.

        Returns:
            The same IRProgram instance, mutated in-place with error-handling
            fields populated.
        """
        self._reset_whenever_state()

        # Build a mapping from paragraph name → AST paragraph node
        ast_paragraphs = self._collect_ast_paragraphs(ast_root)

        for ir_para in ir_program.control_flow.paragraphs:
            ast_para = ast_paragraphs.get(ir_para.name)
            if ast_para is None:
                logger.debug(f"No AST paragraph found for IR paragraph '{ir_para.name}'")
                continue
            self._enrich_paragraph(ir_para, ast_para)

        # Also process any EXEC SQL/CICS that live outside paragraphs
        # (e.g., in the MAIN pseudo-paragraph from inline statements)
        self._process_loose_exec_blocks(ir_program, ast_root)

        logger.info(
            f"IRParser enriched {ir_program.program_name}: "
            f"{len(ir_program.control_flow.paragraphs)} paragraphs processed"
        )
        return ir_program

    def parse_error_handlers(
        self,
        stmt_node: Dict[str, Any],
    ) -> List[IRErrorHandler]:
        """
        Extract error handlers from a single ANTLR AST statement node.

        Called during the paragraph walk on each statement node. Looks for
        child phrase nodes (at_end_phrase, invalid_key_phrase, etc.) and
        builds IRErrorHandler instances from them.

        Args:
            stmt_node: An ANTLR AST node representing a COBOL statement.

        Returns:
            List of IRErrorHandler instances found on this statement.
        """
        handlers: List[IRErrorHandler] = []
        for phrase_type, handler_type in _PHRASE_TO_HANDLER_TYPE.items():
            phrase_node = _find_child_by_type(stmt_node, phrase_type)
            if phrase_node is not None:
                handler = self._extract_phrase_handler(phrase_node, handler_type)
                handlers.append(handler)
        return handlers

    def parse_exec_sql(
        self,
        stmt_node: Dict[str, Any],
    ) -> Optional[IRSqlContext]:
        """
        Parse an EXEC SQL AST node and return an IRSqlContext.

        Updates internal WHENEVER state if the SQL text contains a
        WHENEVER directive. The returned context carries the current
        WHENEVER state snapshot plus extracted host variables.

        Args:
            stmt_node: An ANTLR AST node for an EXEC SQL block.

        Returns:
            IRSqlContext populated with WHENEVER state and host variables,
            or None if the node doesn't look like EXEC SQL.
        """
        sql_text = _get_text(stmt_node).upper()
        if "EXEC" not in sql_text or "SQL" not in sql_text:
            return None

        # Check for WHENEVER directive and update state
        self._update_whenever_state(sql_text)

        # Extract host variables (prefixed with : in EXEC SQL)
        host_vars = self._extract_host_variables(sql_text)

        # Extract cursor name if present
        cursor_name = self._extract_cursor_name(sql_text)

        return IRSqlContext(
            whenever_not_found=self._whenever_not_found,
            whenever_sqlerror=self._whenever_sqlerror,
            whenever_sqlwarning=self._whenever_sqlwarning,
            host_variables=host_vars,
            cursor_name=cursor_name,
        )

    def parse_exec_cics(
        self,
        stmt_node: Dict[str, Any],
    ) -> Optional[IRCicsContext]:
        """
        Parse an EXEC CICS AST node and return an IRCicsContext.

        Extracts the CICS command name, RESP/RESP2 field references,
        and any per-RESP-value checks from the AST.

        Args:
            stmt_node: An ANTLR AST node for an EXEC CICS block.

        Returns:
            IRCicsContext populated with command and RESP fields,
            or None if the node doesn't look like EXEC CICS.
        """
        raw_text = _get_text(stmt_node)
        upper_text = raw_text.upper()
        if "EXEC" not in upper_text or "CICS" not in upper_text:
            return None

        # Extract command name (first word after EXEC CICS)
        command = self._extract_cics_command(upper_text)

        # Extract RESP / RESP2 field names
        resp_field = self._extract_resp_field(raw_text)
        resp2_field = self._extract_resp2_field(raw_text)

        # Extract resp_checks from surrounding IF blocks (if AST provides them)
        resp_checks = self._extract_resp_checks(stmt_node)

        return IRCicsContext(
            resp_field=resp_field,
            resp2_field=resp2_field,
            command=command,
            resp_checks=resp_checks,
        )

    # ------------------------------------------------------------------
    # Private: paragraph enrichment
    # ------------------------------------------------------------------

    def _enrich_paragraph(
        self,
        ir_para: IRParagraph,
        ast_para: Dict[str, Any],
    ) -> None:
        """Enrich a single IR paragraph with error-handling data from its AST.

        Uses two strategies:
        1. If IR statements carry ``_ast_node`` references (set by
           ``AntlrIrBuilder._process_sentence``), use them directly.
        2. Otherwise, fall back to positional alignment between the
           collected AST statement list and the IR statement list.
        """
        # Collect AST statements for fallback alignment
        ast_statements = self._collect_ast_statements(ast_para)

        ast_idx = 0
        for ir_stmt in ir_para.statements:
            # Strategy 1: use stored AST node reference
            ast_stmt = ir_stmt.metadata.get("_ast_node")

            # Strategy 2: positional fallback
            if ast_stmt is None and ast_idx < len(ast_statements):
                ast_stmt = ast_statements[ast_idx]
                ast_idx += 1
            elif ast_stmt is not None:
                # Advance fallback index to stay in sync
                ast_idx += 1

            if ast_stmt is None:
                continue

            stmt_type = ast_stmt.get("type", "")

            # Extract error handlers for statements that can carry them
            if stmt_type in _FILE_IO_STMTS | _ARITHMETIC_STMTS | _CALL_STMTS | _STRING_STMTS:
                handlers = self.parse_error_handlers(ast_stmt)
                if handlers:
                    self._attach_error_handlers(ir_stmt, handlers)

            # Handle EXEC SQL
            if self._is_exec_sql_node(ast_stmt):
                sql_ctx = self.parse_exec_sql(ast_stmt)
                if sql_ctx:
                    ir_stmt.metadata["sql_context"] = sql_ctx.to_dict()

            # Handle EXEC CICS
            if self._is_exec_cics_node(ast_stmt):
                cics_ctx = self.parse_exec_cics(ast_stmt)
                if cics_ctx:
                    ir_stmt.metadata["cics_context"] = cics_ctx.to_dict()

            # Clean up _ast_node reference to avoid serialization issues
            ir_stmt.metadata.pop("_ast_node", None)

    def _attach_error_handlers(
        self,
        ir_stmt: IRStatement,
        handlers: List[IRErrorHandler],
    ) -> None:
        """Attach extracted error handlers to an IR statement's metadata."""
        existing = ir_stmt.metadata.get("error_handlers", [])
        for h in handlers:
            existing.append(h.to_dict())
        ir_stmt.metadata["error_handlers"] = existing


    # ------------------------------------------------------------------
    # Private: error-handler extraction
    # ------------------------------------------------------------------

    def _extract_phrase_handler(
        self,
        phrase_node: Dict[str, Any],
        handler_type: str,
    ) -> IRErrorHandler:
        """
        Build an IRErrorHandler from an ANTLR AST phrase node.

        Traverses the phrase node's children to collect the body statements
        that execute when the error condition fires.

        Args:
            phrase_node: ANTLR AST node (e.g., at_end_phrase, invalid_key_phrase).
            handler_type: The handler type string (e.g., "AT_END", "INVALID_KEY").

        Returns:
            An IRErrorHandler with the handler_type and body populated.
        """
        body_statements: List[IRStatement] = []

        # Phrase nodes contain nested statements as children
        for child in phrase_node.get("children", []):
            child_type = child.get("type", "")
            if child_type == "sentence":
                # Sentence contains one or more statements
                for stmt_child in child.get("children", []):
                    if stmt_child.get("type", "").endswith("_statement"):
                        body_statements.append(
                            IRStatement(
                                stmt_type=self._map_stmt_type(stmt_child.get("type", "")),
                                metadata={
                                    "raw_text": _get_text(stmt_child),
                                    "original_type": stmt_child.get("type"),
                                    "line": stmt_child.get("startLine"),
                                },
                            )
                        )
            elif child_type.endswith("_statement"):
                body_statements.append(
                    IRStatement(
                        stmt_type=self._map_stmt_type(child_type),
                        metadata={
                            "raw_text": _get_text(child),
                            "original_type": child_type,
                            "line": child.get("startLine"),
                        },
                    )
                )

        return IRErrorHandler(handler_type=handler_type, body=body_statements)

    # ------------------------------------------------------------------
    # Private: EXEC SQL helpers
    # ------------------------------------------------------------------

    def _update_whenever_state(self, sql_text: str) -> None:
        """Update WHENEVER state from an EXEC SQL text."""
        match = _WHENEVER_RE.search(sql_text)
        if not match:
            return

        condition = match.group(1).upper().replace(" ", "_")
        action = match.group(2).strip()

        if "NOT_FOUND" in condition:
            self._whenever_not_found = action
        elif "SQLERROR" in condition:
            self._whenever_sqlerror = action
        elif "SQLWARNING" in condition:
            self._whenever_sqlwarning = action

        logger.debug(f"WHENEVER state updated: {condition} → {action}")

    def _extract_host_variables(self, sql_text: str) -> List[str]:
        """Extract host variable names (prefixed with :) from SQL text."""
        # Match :VARIABLE-NAME patterns in EXEC SQL blocks
        matches = re.findall(r":([A-Za-z][A-Za-z0-9_-]*)", sql_text)
        return list(dict.fromkeys(matches))  # deduplicate, preserve order

    def _extract_cursor_name(self, sql_text: str) -> Optional[str]:
        """Extract cursor name from DECLARE CURSOR or OPEN/CLOSE/FETCH statements."""
        patterns = [
            r"DECLARE\s+(\w+)\s+CURSOR",
            r"OPEN\s+(\w+)",
            r"CLOSE\s+(\w+)",
            r"FETCH\s+(\w+)",
        ]
        for pattern in patterns:
            match = re.search(pattern, sql_text, re.IGNORECASE)
            if match:
                return match.group(1)
        return None

    def _build_sql_context(self, sql_text: str) -> IRSqlContext:
        """
        Build an IRSqlContext from EXEC SQL AST text.

        Captures the current WHENEVER state snapshot and extracts
        host variables and cursor name from the SQL text.
        """
        self._update_whenever_state(sql_text)
        return IRSqlContext(
            whenever_not_found=self._whenever_not_found,
            whenever_sqlerror=self._whenever_sqlerror,
            whenever_sqlwarning=self._whenever_sqlwarning,
            host_variables=self._extract_host_variables(sql_text),
            cursor_name=self._extract_cursor_name(sql_text),
        )

    # ------------------------------------------------------------------
    # Private: EXEC CICS helpers
    # ------------------------------------------------------------------

    def _extract_cics_command(self, upper_text: str) -> Optional[str]:
        """Extract the CICS command name from EXEC CICS text."""
        match = _CICS_COMMAND_RE.search(upper_text)
        return match.group(1) if match else None

    def _extract_resp_field(self, raw_text: str) -> Optional[str]:
        """Extract the RESP field name from EXEC CICS text."""
        match = _RESP_RE.search(raw_text)
        return match.group(1) if match else None

    def _extract_resp2_field(self, raw_text: str) -> Optional[str]:
        """Extract the RESP2 field name from EXEC CICS text."""
        match = _RESP2_RE.search(raw_text)
        return match.group(1) if match else None

    def _extract_resp_checks(
        self,
        stmt_node: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """
        Extract RESP-value checks from IF blocks following an EXEC CICS.

        Looks at sibling nodes after the EXEC CICS for patterns like:
            IF WS-RESP = DFHRESP(NOTFND)
            IF WS-RESP NOT = 0

        Returns a list of dicts: [{"resp_value": int, "action": str}, ...]
        """
        resp_checks: List[Dict[str, Any]] = []

        # Look for evaluate/if siblings that reference RESP fields
        parent = stmt_node.get("_parent")
        if parent is None:
            return resp_checks

        siblings = parent.get("children", [])
        found_self = False
        for sibling in siblings:
            if sibling is stmt_node:
                found_self = True
                continue
            if not found_self:
                continue

            sib_type = sibling.get("type", "")
            if sib_type in ("if_statement", "evaluate_statement"):
                sib_text = _get_text(sibling).upper()
                if "RESP" in sib_text or "DFHRESP" in sib_text:
                    # Extract DFHRESP value if present
                    dfhresp_match = re.search(
                        r"DFHRESP\s*\(\s*(\w+)\s*\)", sib_text
                    )
                    if dfhresp_match:
                        resp_checks.append({
                            "resp_symbolic": dfhresp_match.group(1),
                            "action": "conditional_block",
                            "line": sibling.get("startLine"),
                        })
                # Stop after first non-RESP sibling to avoid over-reaching
                elif sib_type.endswith("_statement"):
                    break

        return resp_checks

    # ------------------------------------------------------------------
    # Private: AST collection helpers
    # ------------------------------------------------------------------

    def _collect_ast_paragraphs(
        self,
        ast_root: Dict[str, Any],
    ) -> Dict[str, Dict[str, Any]]:
        """Build a mapping from paragraph name → AST paragraph node."""
        result: Dict[str, Dict[str, Any]] = {}
        para_nodes = _find_descendants_by_type(ast_root, "paragraph")
        for para_node in para_nodes:
            name_node = _find_child_by_type(para_node, "paragraph_name")
            if name_node:
                word_node = _find_child_by_type(name_node, "cobol_word")
                name = _get_text(word_node) if word_node else _get_text(name_node)
                if name:
                    result[name] = para_node
        return result

    def _collect_ast_statements(
        self,
        ast_para: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Collect all statement-level AST nodes from a paragraph node."""
        statements: List[Dict[str, Any]] = []
        sentences = _find_children_by_type(ast_para, "sentence")
        for sentence in sentences:
            for child in sentence.get("children", []):
                if child.get("type", "").endswith("_statement"):
                    statements.append(child)
        return statements

    def _is_exec_sql_node(self, node: Dict[str, Any]) -> bool:
        """Check if an AST node represents an EXEC SQL block."""
        node_type = node.get("type", "")
        if "exec_sql" in node_type.lower():
            return True
        text = _get_text(node).upper()
        return "EXEC SQL" in text and node_type in ("exec_sql_statement", "native_cobol_statement")

    def _is_exec_cics_node(self, node: Dict[str, Any]) -> bool:
        """Check if an AST node represents an EXEC CICS block."""
        node_type = node.get("type", "")
        if "exec_cics" in node_type.lower():
            return True
        text = _get_text(node).upper()
        return "EXEC CICS" in text and node_type in ("exec_cics_statement", "native_cobol_statement")

    def _process_loose_exec_blocks(
        self,
        ir_program: IRProgram,
        ast_root: Dict[str, Any],
    ) -> None:
        """
        Process EXEC SQL/CICS blocks that may not be inside named paragraphs.

        These can appear in the MAIN pseudo-paragraph or in sections without
        explicit paragraph names. Also handles _ast_node-based enrichment
        for the MAIN paragraph and cleans up _ast_node references.
        """
        # Enrich MAIN paragraph statements that have _ast_node references
        for ir_para in ir_program.control_flow.paragraphs:
            if ir_para.name == "MAIN":
                for ir_stmt in ir_para.statements:
                    ast_stmt = ir_stmt.metadata.get("_ast_node")
                    if ast_stmt is None:
                        continue

                    stmt_type = ast_stmt.get("type", "")

                    # Extract error handlers
                    if stmt_type in _FILE_IO_STMTS | _ARITHMETIC_STMTS | _CALL_STMTS | _STRING_STMTS:
                        handlers = self.parse_error_handlers(ast_stmt)
                        if handlers and "error_handlers" not in ir_stmt.metadata:
                            self._attach_error_handlers(ir_stmt, handlers)

                    # Handle EXEC SQL
                    if self._is_exec_sql_node(ast_stmt) and "sql_context" not in ir_stmt.metadata:
                        sql_ctx = self.parse_exec_sql(ast_stmt)
                        if sql_ctx:
                            ir_stmt.metadata["sql_context"] = sql_ctx.to_dict()

                    # Handle EXEC CICS
                    if self._is_exec_cics_node(ast_stmt) and "cics_context" not in ir_stmt.metadata:
                        cics_ctx = self.parse_exec_cics(ast_stmt)
                        if cics_ctx:
                            ir_stmt.metadata["cics_context"] = cics_ctx.to_dict()

                    # Clean up _ast_node reference
                    ir_stmt.metadata.pop("_ast_node", None)

        # Update WHENEVER state from any loose EXEC SQL nodes in the AST
        for node in _find_descendants_by_type(ast_root, "exec_sql_statement"):
            sql_text = _get_text(node).upper()
            self._update_whenever_state(sql_text)

    def _reset_whenever_state(self) -> None:
        """Reset WHENEVER state for a new program."""
        self._whenever_not_found = None
        self._whenever_sqlerror = None
        self._whenever_sqlwarning = None

    def reset_program_state(self) -> None:
        """Public API: reset all per-program state for batch reuse.

        Called automatically by ``enrich_program()`` — exposed publicly so
        callers that reuse a single IRParser across programs in a batch wave
        can reset explicitly at program boundaries if needed.
        """
        self._reset_whenever_state()

    @staticmethod
    def _map_stmt_type(antlr_type: str) -> str:
        """Map an ANTLR statement type string to an IRStatementType value."""
        mapping = {
            "move_statement": "MOVE",
            "compute_statement": "COMPUTE",
            "add_statement": "ADD",
            "subtract_statement": "SUBTRACT",
            "multiply_statement": "MULTIPLY",
            "divide_statement": "DIVIDE",
            "if_statement": "IF",
            "evaluate_statement": "EVALUATE",
            "perform_statement": "PERFORM",
            "call_statement": "CALL",
            "display_statement": "DISPLAY",
            "accept_statement": "ACCEPT",
            "read_statement": "READ",
            "write_statement": "WRITE",
            "rewrite_statement": "REWRITE",
            "delete_statement": "DELETE",
            "open_statement": "OPEN",
            "close_statement": "CLOSE",
            "set_statement": "SET",
            "initialize_statement": "INITIALIZE",
            "string_statement": "STRING",
            "unstring_statement": "UNSTRING",
            "inspect_statement": "INSPECT",
            "search_statement": "SEARCH",
            "exit_statement": "EXIT",
            "goback_statement": "GOBACK",
            "stop_statement": "STOP",
            "continue_statement": "CONTINUE",
            "go_to_statement": "GOTO",
        }
        return mapping.get(antlr_type, "UNKNOWN")
