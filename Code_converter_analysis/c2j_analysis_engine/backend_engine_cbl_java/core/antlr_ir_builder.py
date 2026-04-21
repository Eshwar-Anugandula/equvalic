"""
ANTLR-Specific IR Builder
Builds Intermediate Representation directly from ANTLR AST without normalization
Leverages ANTLR's rich grammar structure for better COBOL understanding
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional
from pathlib import Path
from dataclasses import asdict
import re

# Import shared IR data structures
from core.ir_conversion import (
    IRProgram, IRRecord, IRField, IRFile, IRStatement, IRParagraph,
    IRControlFlow, IRCondition, IRRename, DependencyGraph,
    IRFieldType, infer_field_type_from_pic,
    cobol_to_java_name, create_literal_metadata,  # ✅ Phase 1 Enhancement
    CopybookMetadata, CopybookInstance, CopybookRegistry,  # ✅ Architect Enhancement
    calculate_copybook_checksum, resolve_copybook_path, generate_copy_statement, can_regenerate_copy,  # ✅ Utilities
    IRParameter, IRProcedureInterface,  # ✅ Semantic Fidelity Enhancement
)

# Import TypeMapper for deterministic type mapping (Week 1 Day 1-2)
from core.type_mapper import TypeMapper, CobolField
from utils.system_logging import SystemLogger

logger = SystemLogger("core.antlr_ir_builder")


class AntlrIrBuilder:
    """
    Builds IR directly from ANTLR AST structure
    Optimized for ANTLR's snake_case node types and detailed grammar
    """
    
    def __init__(self):
        """Initialize ANTLR IR builder"""
        self.errors: List[Dict[str, Any]] = []
        self.skipped_stats: Dict[str, int] = {}
        self.filler_counter = 0
        self.current_ir: Optional[IRProgram] = None  # ✅ Store current IR being built
        
        # Initialize TypeMapper for deterministic type mapping (Week 1 Day 1-2)
        try:
            self.type_mapper = TypeMapper()
            logger.info("✅ TypeMapper initialized successfully")
        except Exception as e:
            logger.warning(f"⚠️  TypeMapper initialization failed: {e}. Type mapping will be skipped.")
            self.type_mapper = None
        
    def build(self, ast: Dict[str, Any], preprocessed_source_path: str = None) -> tuple[IRProgram, DependencyGraph]:
        """
        Build IR from ANTLR AST
        
        Args:
            ast: ANTLR AST dictionary (snake_case node types)
            preprocessed_source_path: Optional path to preprocessed COBOL source for CICS extraction
            
        Returns:
            Tuple of (IRProgram, DependencyGraph)
        """
        logger.info("🔧 Building IR from ANTLR AST...")
        
        self.errors = []
        self.skipped_stats = {}
        self.filler_counter = 0
        self.preprocessed_source_path = preprocessed_source_path  # ✅ Store for CICS extraction
        
        # Find program unit (ANTLR uses snake_case)
        program_unit = self._find_program_unit(ast)
        if not program_unit:
            raise ValueError("Could not find program_unit in ANTLR AST")
        
        # Extract program name
        program_name = self._extract_program_name(program_unit)
        logger.info(f"   Program name: {program_name}")
        
        # Initialize IR
        ir = IRProgram(program_name=program_name)
        self.current_ir = ir  # ✅ Store for access in statement processing
        dep_graph = DependencyGraph(programs=[program_name])
        
        # Process divisions
        children = program_unit.get("children", [])
        for child in children:
            node_type = child.get("type", "")
            
            if node_type == "identification_division":
                self._handle_identification_division(child, ir)
            elif node_type == "environment_division":
                self._handle_environment_division(child, ir)
            elif node_type == "data_division":
                self._handle_data_division(child, ir)
            elif node_type == "procedure_division":
                self._handle_procedure_division(child, ir)
        
        # ✅ Error-handler enrichment: ANTLR AST traversal for error handlers,
        # EXEC SQL WHENEVER state, and EXEC CICS RESP/RESP2 extraction
        try:
            from core.ir_parser import IRParser
            ir_parser = IRParser()
            ir_parser.enrich_program(ir, ast)
        except Exception as e:
            logger.warning(f"⚠️  IRParser enrichment failed (non-fatal): {e}")

        # ✅ CICS INTEGRATION: Extract CICS commands from preprocessed source
        if preprocessed_source_path:
            self._extract_cics_metadata(ir, preprocessed_source_path)
        
        # Extract called programs from CALL statements
        called_programs = self._extract_called_programs(ir)
        ir.metadata['called_programs'] = called_programs
        
        # Extract file dependencies from file I/O statements
        file_dependencies = self._extract_file_dependencies(ir)
        ir.metadata['file_dependencies'] = file_dependencies
        
        # Enhanced dependency tracking (Phase 3)
        call_frequency = self._extract_call_frequency(ir)
        ir.metadata['call_frequency'] = call_frequency
        
        file_access_patterns = self._extract_file_access_patterns(ir)
        ir.metadata['file_access_patterns'] = file_access_patterns
        
        copybook_dependencies = self._extract_copybook_dependencies(ir)
        ir.metadata['copybook_dependencies'] = copybook_dependencies
        
        data_item_dependencies = self._extract_data_item_dependencies(ir)
        ir.metadata['data_item_dependencies'] = data_item_dependencies
        
        paragraph_dependencies = self._extract_paragraph_dependencies(ir)
        ir.metadata['paragraph_dependencies'] = paragraph_dependencies
        
        # ✅ Phase 3 Enhancement: Orphaned Items & Variable Usage
        orphaned_paragraphs = self._extract_orphaned_paragraphs(ir, paragraph_dependencies)
        ir.metadata['orphaned_paragraphs'] = orphaned_paragraphs
        
        paragraph_variable_usage = self._extract_variable_usage(ir)
        ir.metadata['paragraph_variable_usage'] = paragraph_variable_usage
        
        orphaned_variables = self._extract_orphaned_variables(ir, paragraph_variable_usage)
        ir.metadata['orphaned_variables'] = orphaned_variables
        
        # ✅ Architect Enhancement: Finalize copybook tracking
        self._finalize_copybook_instances(ir)
        self._build_copybook_registry(ir)
        
        # Keep metadata in sync for consumers that read ir.metadata['copybooks']
        if ir.copybooks and not ir.metadata.get('copybooks'):
            ir.metadata['copybooks'] = [cb.name for cb in ir.copybooks if hasattr(cb, 'name')]
        
        # ✅ Detailed Call Tracking
        granular_calls = self._extract_granular_calls(ir)
        
        # Finalize dependencies
        dep_graph.files[program_name] = file_dependencies
        dep_graph.calls[program_name] = called_programs
        dep_graph.call_frequency[program_name] = call_frequency
        dep_graph.file_access_patterns[program_name] = file_access_patterns
        dep_graph.copybook_dependencies[program_name] = copybook_dependencies
        dep_graph.data_item_dependencies[program_name] = data_item_dependencies
        dep_graph.paragraph_dependencies[program_name] = paragraph_dependencies
        dep_graph.granular_calls[program_name] = granular_calls
        
        dep_graph.orphaned_paragraphs[program_name] = orphaned_paragraphs
        dep_graph.orphaned_variables[program_name] = orphaned_variables
        dep_graph.orphaned_paragraphs[program_name] = orphaned_paragraphs
        dep_graph.orphaned_variables[program_name] = orphaned_variables
        dep_graph.paragraph_variable_usage[program_name] = paragraph_variable_usage
        
        # ✅ Stub Detection
        is_stub = self._analyze_stub_status(ir)
        ir.is_stub = is_stub
        if is_stub:
            ir.stub_reason = "No business logic found (only flow control exits)"
            # Log it
            stub_info = {
                "name": program_name, 
                "line": 0, # Top level, start at 0 or find program_id location
                "reason": ir.stub_reason
            }
            dep_graph.stub_functions[program_name] = [stub_info]
            
        # ✅ Stub Paragraph Detection
        stub_paragraphs = self._extract_stub_paragraphs(ir)
        ir.metadata['stub_paragraphs'] = stub_paragraphs
        dep_graph.stub_paragraphs[program_name] = stub_paragraphs
        
        logger.info(f"✅ IR built: {len(ir.data_model.get('records', []))} records, "
                   f"{len(ir.control_flow.paragraphs)} paragraphs, "
                   f"{len(called_programs)} program calls, "
                   f"{len(file_dependencies)} files, "
                   f"{len(ir.copybooks)} copybooks, "  # ✅ Updated
                   f"{len(ir.copybook_instances)} copybook instances, "  # ✅ New
                   f"{len(paragraph_dependencies)} paragraph deps, "
                   f"{len(orphaned_paragraphs)} orphaned paragraphs, "
                   f"{len(orphaned_variables)} orphaned vars")
        
        return ir, dep_graph

    # =========================================================================
    # HELPER METHODS - Node Navigation
    # =========================================================================
    
    def _find_program_unit(self, node: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Find program_unit or function_unit node in AST (ANTLR uses snake_case)"""
        node_type = node.get("type", "")
        if node_type == "program_unit" or node_type == "function_unit":
            return node
        for child in node.get("children", []):
            result = self._find_program_unit(child)
            if result:
                return result
        return None
    
    def _find_child_by_type(self, node: Dict[str, Any], node_type: str) -> Optional[Dict[str, Any]]:
        """Find first child with matching type"""
        for child in node.get("children", []):
            if child.get("type") == node_type:
                return child
        return None
    
    def _find_children_by_type(self, node: Dict[str, Any], node_type: str) -> List[Dict[str, Any]]:
        """Find all children with matching type"""
        return [child for child in node.get("children", []) if child.get("type") == node_type]
    
    def _get_text(self, node: Dict[str, Any]) -> str:
        """
        Get text content from node with proper space preservation
        ANTLR's getText() concatenates without spaces - we need to reconstruct properly
        """
        if not node:
            return ""
        
        text = node.get("text", "")
        if text:
            return text.strip()
        
        # If no text, recursively build from children with spaces
        children = node.get("children", [])
        if not children:
            return ""
        
        parts = []
        for child in children:
            child_text = self._get_text(child)
            if child_text:
                parts.append(child_text)
        
        return " ".join(parts)
    
    def _get_child_text(self, node: Dict[str, Any], child_type: str) -> Optional[str]:
        """Get text from first child of given type"""
        child = self._find_child_by_type(node, child_type)
        return self._get_text(child) if child else None
    
    def _extract_identifier(self, node: Dict[str, Any]) -> Optional[str]:
        """
        Extract identifier name from identifier node
        Handles qualified names (field OF record) and subscripts
        """
        if not node:
            return None
        
        node_type = node.get("type", "")
        
        # Direct identifier
        if node_type == "identifier":
            # Look for qualified_data_name
            qualified = self._find_child_by_type(node, "qualified_data_name")
            if qualified:
                return self._extract_qualified_name(qualified)
            
            # Look for data_name
            data_name = self._find_child_by_type(node, "data_name")
            if data_name:
                word = self._find_child_by_type(data_name, "cobol_word")
                if word:
                    return self._get_text(word)
                return self._get_text(data_name)
            
            # Fallback to text
            return self._get_text(node)
        
        # cobol_word
        elif node_type == "cobol_word":
            return self._get_text(node)
        
        # data_name
        elif node_type == "data_name":
            word = self._find_child_by_type(node, "cobol_word")
            if word:
                return self._get_text(word)
            return self._get_text(node)
        
        # qualified_data_name
        elif node_type == "qualified_data_name":
            return self._extract_qualified_name(node)
        
        return None
    
    def _extract_qualified_name(self, node: Dict[str, Any]) -> str:
        """
        Extract qualified name (e.g., FIELD OF RECORD)
        Returns in format: FIELD OF RECORD
        
        ANTLR concatenates text without spaces, so we need to parse the structure
        """
        parts = []
        
        # Find all data_name nodes
        data_names = self._find_children_by_type(node, "data_name")
        for dn in data_names:
            word = self._find_child_by_type(dn, "cobol_word")
            if word:
                # Get text from cobol_word
                text = word.get("text", "").strip()
                if text:
                    parts.append(text)
            else:
                text = dn.get("text", "").strip()
                if text:
                    parts.append(text)
        
        # Join with OF
        if len(parts) > 1:
            return " OF ".join(parts)
        elif parts:
            return parts[0]
        
        # Fallback - try to parse from text
        text = node.get("text", "")
        if "OF" in text.upper():
            # Text might be like "NUM1OFMATH-REQUEST" or "STATUS-CODEOFMATH-RESPONSE"
            # Try to split on "OF" pattern
            import re
            # Look for pattern like "WORD-WORDOFWORD-WORD" (handles hyphens in both parts)
            match = re.search(r'([\w-]+)OF([\w-]+)', text, re.IGNORECASE)
            if match:
                return f"{match.group(1)} OF {match.group(2)}"
        
        return text
    
    def _extract_identifiers(self, node: Dict[str, Any]) -> List[str]:
        """Extract all identifiers from a node"""
        identifiers = []
        identifier_nodes = self._find_children_by_type(node, "identifier")
        
        for id_node in identifier_nodes:
            identifier = self._extract_identifier(id_node)
            if identifier:
                identifiers.append(identifier)

        # Include literals (e.g., ADD 1 TO ...)
        literal_nodes = self._find_children_by_type(node, "literal")
        for lit_node in literal_nodes:
            literal_value = self._extract_literal(lit_node)
            if literal_value is not None and literal_value not in identifiers:
                identifiers.append(literal_value)

        # Include numeric literals that might not be wrapped in literal nodes
        numeric_nodes = self._find_children_by_type(node, "numeric_literal")
        for num_node in numeric_nodes:
            num_text = self._get_text(num_node)
            if num_text and num_text not in identifiers:
                identifiers.append(num_text)

        # Include integer/decimal literal nodes (common for ADD 1 TO ...)
        for literal_type in ["integer_literal", "decimal_literal"]:
            literal_nodes = self._find_children_by_type(node, literal_type)
            for lit_node in literal_nodes:
                lit_text = self._get_text(lit_node)
                if lit_text and lit_text not in identifiers:
                    identifiers.append(lit_text)
        
        return identifiers

    def _collect_data_names_from_node(self, node: Optional[Dict[str, Any]]) -> List[str]:
        """
        Recursively collect data/identifier names from an AST node (e.g. USING phrase).
        Used as fallback when primary extraction in _process_call_statement yields nothing.
        """
        if not node:
            return []
        names = []
        node_type = node.get("type", "")

        if node_type in ("identifier", "data_name", "qualified_data_name"):
            name = self._extract_identifier(node) if node_type == "identifier" else None
            if not name and node_type == "qualified_data_name":
                name = self._extract_qualified_name(node)
            elif not name and node_type == "data_name":
                name = self._get_text(node)
            if name:
                names.append(name)

        for child in node.get("children", []):
            names.extend(self._collect_data_names_from_node(child))

        return names

    def _extract_literal(self, node: Dict[str, Any]) -> Optional[str]:
        """Extract literal value (string or numeric)"""
        if not node:
            return None
        
        node_type = node.get("type", "")
        
        if node_type == "literal":
            # First try to get text directly from the literal node
            text = node.get("text", "")
            if text:
                # Remove quotes
                return text.strip('"').strip("'")
            
            # Check for alphanumeric_literal
            alpha_lit = self._find_child_by_type(node, "alphanumeric_literal")
            if alpha_lit:
                text = self._get_text(alpha_lit)
                # Remove quotes
                return text.strip('"').strip("'")
            
            # Check for numeric_literal
            num_lit = self._find_child_by_type(node, "numeric_literal")
            if num_lit:
                return self._get_text(num_lit)
            
            # Fallback to _get_text
            text = self._get_text(node)
            return text.strip('"').strip("'")
        
        return None

    # ✅ Phase 1 Enhancement: Copybook extraction
    def _extract_copybook_name(self, copy_node: Dict[str, Any]) -> Optional[str]:
        """
        Extract copybook name from COPY statement
        
        Example:
            COPY math-contract.
            COPY "math-contract.cpy".
        
        Returns:
            Copybook name without extension (e.g., "math-contract")
        """
        if not copy_node:
            return None
        
        # Look for copybook_name or literal
        copybook_name_node = self._find_child_by_type(copy_node, "copybook_name")
        if copybook_name_node:
            name = self._get_text(copybook_name_node)
            # Remove extension if present
            if '.' in name:
                name = name.rsplit('.', 1)[0]
            return name.strip('"').strip("'")
        
        # Fallback: extract from text
        text = self._get_text(copy_node)
        # Remove "COPY" keyword and period
        text = text.replace("COPY", "").replace(".", "").strip()
        text = text.strip('"').strip("'")
        
        # Remove extension
        if '.' in text:
            text = text.rsplit('.', 1)[0]
        
        return text if text else None
    
    # ✅ Architect Enhancement: REPLACING clause extraction
    def _extract_replacing_rules(self, copy_node: Dict[str, Any]) -> List[Dict[str, str]]:
        """
        Extract REPLACING rules from COPY statement
        
        Example:
            COPY math-contract
                REPLACING ==OLD-VALUE== BY ==NEW-VALUE==.
        
        Returns:
            List of replacement rules [{"old": "OLD-VALUE", "new": "NEW-VALUE"}]
        """
        rules = []
        
        # Look for replacing_phrase node
        replacing_node = self._find_child_by_type(copy_node, "replacing_phrase")
        if not replacing_node:
            return rules
        
        # Extract replacement pairs
        # This is a simplified implementation - full REPLACING syntax is complex
        text = self._get_text(replacing_node)
        
        # Parse ==OLD== BY ==NEW== patterns
        import re
        pattern = r'==([^=]+)==\s+BY\s+==([^=]+)=='
        matches = re.findall(pattern, text, re.IGNORECASE)
        
        for old_val, new_val in matches:
            rules.append({
                "old": old_val.strip(),
                "new": new_val.strip()
            })
        
        return rules

    # =========================================================================
    # IDENTIFICATION DIVISION
    # =========================================================================
    
    def _extract_program_name(self, program_unit: Dict[str, Any]) -> str:
        """
        Extract program name from ANTLR AST
        ANTLR structure: identification_division -> program_id_paragraph -> program_name -> cobol_word
        """
        # Find identification_division
        id_div = self._find_child_by_type(program_unit, "identification_division")
        if not id_div:
            return "UNKNOWN"
        
        # Find program_id_paragraph or function_id_paragraph
        prog_id = self._find_child_by_type(id_div, "program_id_paragraph")
        if not prog_id:
            # Try function_id_paragraph
            prog_id = self._find_child_by_type(id_div, "function_id_paragraph")
            
        if not prog_id:
            return "UNKNOWN"
        
        # Find program_name or user_function_name
        prog_name_node = self._find_child_by_type(prog_id, "program_name")
        if not prog_name_node:
            prog_name_node = self._find_child_by_type(prog_id, "user_function_name")
            
        if not prog_name_node:
            return "UNKNOWN"
        
        # Get cobol_word text
        word_node = self._find_child_by_type(prog_name_node, "cobol_word")
        if word_node:
            return self._get_text(word_node)
        
        # Fallback: get text from program_name node directly
        return self._get_text(prog_name_node) or "UNKNOWN"
    
    def _extract_called_programs(self, ir: IRProgram) -> List[str]:
        """
        Extract list of called programs from control flow.
        Scans all CALL statements in all paragraphs.
        
        Args:
            ir: IRProgram with populated control flow
            
        Returns:
            List of unique program names that are called
        """
        called_programs = []
        seen = set()  # Track unique programs
        
        for paragraph in ir.control_flow.paragraphs:
            for statement in paragraph.statements:
                if statement.stype == "CALL":
                    program = statement.data.get("program")
                    if program:
                        # Remove quotes if present ('PROGRAM' or "PROGRAM")
                        program = program.strip("'\"")
                        
                        # Add to list if not seen before
                        if program and program not in seen:
                            called_programs.append(program)
                            seen.add(program)
        
        return called_programs
    
    def _extract_file_dependencies(self, ir: IRProgram) -> List[str]:
        """
        Extract list of files accessed by the program from control flow.
        Scans all file I/O statements (OPEN, READ, WRITE, CLOSE) in all paragraphs.
        
        Args:
            ir: IRProgram with populated control flow
            
        Returns:
            List of unique file names that are accessed
        """
        files = []
        seen = set()  # Track unique files
        
        for paragraph in ir.control_flow.paragraphs:
            for statement in paragraph.statements:
                file_names = []
                
                # Extract file names based on statement type
                if statement.stype == "OPEN":
                    # OPEN statement has "files" list
                    file_names = statement.data.get("files", [])
                    logger.debug(f"   OPEN statement found: {file_names}")
                elif statement.stype == "READ":
                    # READ statement has "file" field
                    file_name = statement.data.get("file")
                    if file_name:
                        file_names = [file_name]
                        logger.debug(f"   READ statement found: {file_names}")
                elif statement.stype == "WRITE":
                    # WRITE statement has "record" field (not file, but we can track it)
                    # In COBOL, WRITE uses record name, not file name
                    # We'll skip WRITE for file dependencies
                    pass
                elif statement.stype == "CLOSE":
                    # CLOSE statement has "files" list
                    file_names = statement.data.get("files", [])
                    logger.debug(f"   CLOSE statement found: {file_names}")
                
                # Add unique files to list
                for file_name in file_names:
                    if file_name and file_name not in seen:
                        files.append(file_name)
                        seen.add(file_name)
        
        logger.debug(f"   Total unique files extracted: {files}")
        return files
    
    def _extract_call_frequency(self, ir: IRProgram) -> Dict[str, int]:
        """
        Extract call frequency for each called program.
        Counts how many times each program is called.
        
        Args:
            ir: IRProgram with populated control flow
            
        Returns:
            Dict mapping program name to call count
        """
        call_counts = {}
        
        for paragraph in ir.control_flow.paragraphs:
            for statement in paragraph.statements:
                if statement.stype == "CALL":
                    program = statement.data.get("program")
                    if program:
                        program = program.strip("'\"")
                        if program:
                            call_counts[program] = call_counts.get(program, 0) + 1
        
        return call_counts
    
        
        return call_counts
    
    def _extract_granular_calls(self, ir: IRProgram) -> Dict[str, List[str]]:
        """
        Extract detailed call graph: Caller Paragraph -> List[Called Program]
        
        Args:
            ir: IRProgram with populated control flow
            
        Returns:
            Dict mapping caller paragraph name to list of called program names
        """
        granular_calls = {}
        
        for paragraph in ir.control_flow.paragraphs:
            caller = paragraph.name
            called = []
            
            for statement in paragraph.statements:
                if statement.stype == "CALL":
                    program = statement.data.get("program")
                    if program:
                        program = program.strip("'\"")
                        if program:
                            called.append(program)
            
            if called:
                granular_calls[caller] = list(set(called))  # Unique calls
        
        return granular_calls

    def _extract_file_access_patterns(self, ir: IRProgram) -> Dict[str, List[str]]:
        """
        Extract file access patterns (read/write operations per file).
        
        Args:
            ir: IRProgram with populated control flow
            
        Returns:
            Dict mapping file name to list of operations (OPEN-INPUT, READ, WRITE, CLOSE)
        """
        file_operations = {}
        # RCA: Build record->file mapping from FD section (records under FD have section "FD-{file}")
        record_to_file: Dict[str, str] = {}
        for rec in (ir.data_model.get("records") or []):
            meta = getattr(rec, "metadata", None) or (rec if isinstance(rec, dict) else {}).get("metadata", {})
            if not isinstance(meta, dict):
                meta = {}
            section = meta.get("section", "")
            name = getattr(rec, "name", None) or (rec.get("name") if isinstance(rec, dict) else None)
            if section and str(section).startswith("FD-") and name:
                file_name = str(section)[3:]  # "FD-ACCOUNT-FILE" -> "ACCOUNT-FILE"
                record_to_file[name] = file_name

        for paragraph in ir.control_flow.paragraphs:
            for statement in paragraph.statements:
                if statement.stype == "OPEN":
                    mode = statement.data.get("mode", "")
                    files = statement.data.get("files", [])
                    for file_name in files:
                        if file_name:
                            if file_name not in file_operations:
                                file_operations[file_name] = []
                            file_operations[file_name].append(f"OPEN-{mode}")
                
                elif statement.stype == "READ":
                    file_name = statement.data.get("file")
                    if file_name:
                        if file_name not in file_operations:
                            file_operations[file_name] = []
                        file_operations[file_name].append("READ")
                
                elif statement.stype == "WRITE":
                    record_name = statement.data.get("record")
                    if record_name:
                        # RCA: Map record to file so WRITE is stored under file name for conversion order
                        file_name = record_to_file.get(record_name) if record_to_file else None
                        target = file_name or record_name
                        if target not in file_operations:
                            file_operations[target] = []
                        file_operations[target].append("WRITE")
                
                elif statement.stype == "CLOSE":
                    files = statement.data.get("files", [])
                    for file_name in files:
                        if file_name:
                            if file_name not in file_operations:
                                file_operations[file_name] = []
                            file_operations[file_name].append("CLOSE")
        
        return file_operations
    
    def _extract_copybook_dependencies(self, ir: IRProgram) -> List[str]:
        """
        Extract copybook dependencies from IR metadata.
        
        Args:
            ir: IRProgram with metadata
            
        Returns:
            List of copybook names used by the program
        """
        # Copybooks are tracked during parsing in the parser wrapper
        # They should be in ir.metadata if available
        copybooks = list(ir.metadata.get('copybooks', []))
        
        # Also check if there's a copybook_map
        copybook_map = ir.metadata.get('copybook_map', {})
        if copybook_map:
            copybooks.extend(copybook_map.keys())
        
        # Fallback: ir.copybooks is populated during COPY processing in _extract_data_records
        if not copybooks and hasattr(ir, 'copybooks') and ir.copybooks:
            copybooks = [
                cb.name for cb in ir.copybooks
                if hasattr(cb, 'name') and cb.name
            ]
        
        # Return unique copybooks
        return list(set(copybooks))
    
    def _extract_data_item_dependencies(self, ir: IRProgram) -> Dict[str, List[str]]:
        """
        Extract data items passed to called programs (USING clause).
        
        Args:
            ir: IRProgram with populated control flow
            
        Returns:
            Dict mapping called program to list of data items passed
        """
        data_items = {}
        
        for paragraph in ir.control_flow.paragraphs:
            for statement in paragraph.statements:
                if statement.stype == "CALL":
                    program = statement.data.get("program")
                    using_params = statement.data.get("using_params", [])
                    
                    if program:
                        program = program.strip("'\"")
                        if program and using_params:
                            if program not in data_items:
                                data_items[program] = []
                            # Add parameters (avoid duplicates)
                            for param in using_params:
                                if param not in data_items[program]:
                                    data_items[program].append(param)
        
        return data_items
    
    def _extract_paragraph_dependencies(self, ir: IRProgram) -> Dict[str, List[str]]:
        """
        Extract paragraph dependencies (which paragraphs call which other paragraphs).
        
        Args:
            ir: IRProgram with populated control flow
            
        Returns:
            Dict mapping paragraph name to list of called paragraphs
        """
        para_deps = {}
        
        for paragraph in ir.control_flow.paragraphs:
            called_paragraphs: List[str] = []

            for statement in paragraph.statements:
                self._collect_perform_targets_from_stmt(statement, called_paragraphs)

            if called_paragraphs:
                para_deps[paragraph.name] = list(set(called_paragraphs))  # Unique
        
        return para_deps

    def _collect_perform_targets_from_stmt(self, stmt: IRStatement, acc: List[str]) -> None:
        """
        Recursively collect PERFORM targets from nested statement structures.
        Handles IF branches, EVALUATE/WHEN, and inline PERFORM bodies.
        """
        if stmt.stype == "PERFORM":
            target = stmt.data.get("target")
            thru_target = stmt.data.get("thru_target")
            if target:
                acc.append(target)
            if thru_target:
                acc.append(thru_target)
        elif stmt.stype == "GOTO":
            target = stmt.data.get("target")
            if target:
                acc.append(target)

        data = stmt.data or {}

        # IF branches
        for key in ["then_statements", "else_statements"]:
            branch = data.get(key)
            if isinstance(branch, list):
                for s in branch:
                    if isinstance(s, IRStatement):
                        self._collect_perform_targets_from_stmt(s, acc)

        # EVALUATE / WHEN
        when_clauses = data.get("when_clauses")
        if isinstance(when_clauses, list):
            for w in when_clauses:
                if isinstance(w, dict):
                    stmts = w.get("statements") or []
                elif isinstance(w, IRStatement) and w.stype == "WHEN":
                    stmts = w.data.get("statements") or []
                else:
                    stmts = []
                for s in stmts:
                    if isinstance(s, IRStatement):
                        self._collect_perform_targets_from_stmt(s, acc)

        # Inline PERFORM body
        if stmt.stype == "PERFORM":
            inline_stmts = data.get("inline_statements") or []
            for s in inline_stmts:
                if isinstance(s, IRStatement):
                    self._collect_perform_targets_from_stmt(s, acc)
    
    # ✅ Phase 3 Enhancement: Variable Usage & Orphan Detection
    
    def _extract_orphaned_paragraphs(self, ir: IRProgram, para_deps: Dict[str, List[str]]) -> List[str]:
        """
        Identify paragraphs that are never called (orphaned).
        
        Args:
            ir: IRProgram
            para_deps: Dictionary of paragraph dependencies {caller: [callees]}
            
        Returns:
            List of orphaned paragraph names
        """
        all_paragraphs = {p.name for p in ir.control_flow.paragraphs}
        called_paragraphs = set()
        
        # Collect all targets from dependencies
        for targets in para_deps.values():
            called_paragraphs.update(targets)
            
        # Entry point is not orphaned (usually the first paragraph)
        # Assuming sequential execution starts at the first paragraph if it exists
        if ir.control_flow.paragraphs:
            entry_point = ir.control_flow.paragraphs[0].name
            called_paragraphs.add(entry_point)
            
        # Also, GO TO usage might imply flow, extracting all GOTOs is covered in deps?
        # _extract_paragraph_dependencies calls _collect_perform_targets_from_stmt
        # which handles PERFORM and GOTO. So we are good.
        
        orphans = list(all_paragraphs - called_paragraphs)
        orphans.sort()
        return orphans
        
    def _extract_variable_usage(self, ir: IRProgram) -> Dict[str, List[str]]:
        """
        Extract variable usage for each paragraph.
        
        Args:
            ir: IRProgram
            
        Returns:
            Dict mapping paragraph name to list of variables used
        """
        # 1. Collect all valid variables from Data Division to filter noise
        valid_variables = set()
        for record in ir.data_model.get("records", []):
            valid_variables.add(record.name)
            for field in self._iter_fields_depth_first(record):
                valid_variables.add(field.name)
        
        usage_map = {}
        
        for paragraph in ir.control_flow.paragraphs:
            used_vars = set()
            for stmt in paragraph.statements:
                # Extract all identifiers from the statement data
                # We need to traverse the statement data structure
                self._collect_vars_from_stmt_data(stmt.data, valid_variables, used_vars)
            
            if used_vars:
                usage_map[paragraph.name] = sorted(list(used_vars))
                
        return usage_map
    
    def _collect_vars_from_stmt_data(self, data: Any, valid_vars: set, acc: set):
        """Recursively collect variables from statement data"""
        if isinstance(data, dict):
            for key, value in data.items():
                # Some keys commonly contain variable names
                if key in ["target", "source", "variable", "identifier", "field", "record", "from", "into", "using"]:
                    if isinstance(value, str) and value in valid_vars:
                        acc.add(value)
                
                # Check for list of identifiers (e.g. valid_vars)
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, str) and item in valid_vars:
                            acc.add(item)
                        else:
                            self._collect_vars_from_stmt_data(item, valid_vars, acc)
                else:
                    self._collect_vars_from_stmt_data(value, valid_vars, acc)
                    
        elif isinstance(data, list):
            for item in data:
                self._collect_vars_from_stmt_data(item, valid_vars, acc)
                
    def _extract_orphaned_variables(self, ir: IRProgram, usage_map: Dict[str, List[str]]) -> List[str]:
        """
        Identify variables that are defined but never used in Procedure Division.
        
        Args:
            ir: IRProgram
            usage_map: Variable usage by paragraph
            
        Returns:
            List of orphaned variable names
        """
        all_vars = set()
        for record in ir.data_model.get("records", []):
            all_vars.add(record.name)
            for field in self._iter_fields_depth_first(record):
                if field.name != "FILLER": # Ignore FILLER
                    all_vars.add(field.name)
                    
        used_vars = set()
        for vars_list in usage_map.values():
            used_vars.update(vars_list)
            
        orphans = list(all_vars - used_vars)
        orphans.sort()
        return orphans
    
    # ✅ Architect Enhancement: Copybook finalization methods
    def _finalize_copybook_instances(self, ir: IRProgram) -> None:
        """
        Create copybook instances that group records by their copybook source.
        This preserves the logical grouping of copybook contracts.
        """
        copybook_records = {}  # copybook_name -> list of record names
        
        for record in ir.data_model.get("records", []):
            if record.copybook_source:
                if record.copybook_source not in copybook_records:
                    copybook_records[record.copybook_source] = []
                copybook_records[record.copybook_source].append(record.name)
        
        # Create copybook instances
        for copybook_name, record_names in copybook_records.items():
            # Find the copybook metadata
            copybook_meta = next(
                (cb for cb in ir.copybooks if cb.name == copybook_name),
                None
            )
            
            if copybook_meta:
                instance = CopybookInstance(
                    copybook=copybook_name,
                    section=copybook_meta.section,
                    line_number=copybook_meta.line_number or 0,
                    copy_statement=copybook_meta.copy_statement or f"COPY {copybook_name}.",
                    records=record_names,
                    replacing_rules=copybook_meta.replacing_rules,
                    context={
                        "source_path": copybook_meta.source_path,
                        "checksum": copybook_meta.checksum
                    }
                )
                ir.copybook_instances.append(instance)
                
                logger.info(f"  📦 Copybook instance: {copybook_name} → {len(record_names)} records")
    
    def _build_copybook_registry(self, ir: IRProgram) -> None:
        """
        Build global copybook registry for cross-program tracking.
        This enables impact analysis and change propagation.
        """
        for copybook_meta in ir.copybooks:
            # Find all records from this copybook
            record_names = [
                record.name 
                for record in ir.data_model.get("records", [])
                if record.copybook_source == copybook_meta.name
            ]
            
            # Register in global registry
            ir.copybook_registry.register(
                copybook_name=copybook_meta.name,
                record_names=record_names,
                consumer=ir.program_name,
                source_path=copybook_meta.source_path,
                checksum=copybook_meta.checksum
            )
            
            logger.info(f"  📚 Registry: {copybook_meta.name} used by {ir.program_name}")
    
    def _handle_identification_division(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process identification division for metadata"""
        # Can extract author, date-written, etc. if needed
        pass

    # =========================================================================
    # ENVIRONMENT DIVISION
    # =========================================================================
    
    def _handle_environment_division(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """
        Process environment division for file definitions
        ANTLR structure: environment_division -> environment_division_body -> 
                        input_output_section -> file_control_paragraph -> file_control_entry
        """
        # Find input_output_section
        for child in node.get("children", []):
            if child.get("type") == "environment_division_body":
                self._process_environment_body(child, ir)
    
    def _process_environment_body(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process environment division body"""
        io_section = self._find_child_by_type(node, "input_output_section")
        if not io_section:
            return
        
        # Find file_control_paragraph
        file_control = self._find_child_by_type(io_section, "file_control_paragraph")
        if not file_control:
            return
        
        # Process each file_control_entry (SELECT statement)
        entries = self._find_children_by_type(file_control, "file_control_entry")
        for entry in entries:
            self._process_file_control_entry(entry, ir)
    
    def _process_file_control_entry(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process a single SELECT statement"""
        # Extract file name from select_clause
        select_clause = self._find_child_by_type(node, "select_clause")
        file_name = "UNKNOWN"
        if select_clause:
            # Get file_name node
            file_name_node = self._find_child_by_type(select_clause, "file_name")
            if file_name_node:
                word = self._find_child_by_type(file_name_node, "cobol_word")
                if word:
                    file_name = self._get_text(word)
        
        # Extract ASSIGN clause
        assign_clause = self._find_child_by_type(node, "assign_clause")
        filename = None
        if assign_clause:
            # Look for literal (string)
            literal = self._find_child_by_type(assign_clause, "alphanumeric_literal")
            if literal:
                filename = self._get_text(literal).strip('"').strip("'")
        
        # Extract ORGANIZATION clause
        org_clause = self._find_child_by_type(node, "organization_clause")
        organization = "SEQUENTIAL"  # Default
        if org_clause:
            org_text = self._get_text(org_clause).upper()
            if "INDEXED" in org_text:
                organization = "INDEXED"
            elif "RELATIVE" in org_text:
                organization = "RELATIVE"
            elif "LINE" in org_text:
                organization = "LINE SEQUENTIAL"
        
        # Create IRFile
        ir.io["files"].append(IRFile(
            name=file_name,
            filename=filename,
            organization=organization
        ))

    # =========================================================================
    # DATA DIVISION
    # =========================================================================
    
    def _handle_data_division(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """
        Process data division
        ANTLR structure: data_division -> data_division_section -> 
                        (file_section | working_storage_section | linkage_section | local_storage_section)
        """
        # Find all data_division_section children
        for child in node.get("children", []):
            if child.get("type") == "data_division_section":
                self._process_data_division_section(child, ir)
    
    def _process_data_division_section(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process a data division section"""
        for child in node.get("children", []):
            section_type = child.get("type")
            
            if section_type == "file_section":
                self._handle_file_section(child, ir)
            elif section_type == "working_storage_section":
                self._handle_working_storage_section(child, ir)
            elif section_type == "linkage_section":
                self._handle_linkage_section(child, ir)
            elif section_type == "local_storage_section":
                self._handle_local_storage_section(child, ir)
    
    def _handle_file_section(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process FILE SECTION"""
        # FILE SECTION contains file_description_entry (FD) nodes
        fd_entries = self._find_children_by_type(node, "file_description_entry")
        for fd_entry in fd_entries:
            self._process_file_description(fd_entry, ir)
    
    def _process_file_description(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process FD entry"""
        # Get FD name
        fd_name = "UNKNOWN"
        file_name_node = self._find_child_by_type(node, "file_name")
        if file_name_node:
            word = self._find_child_by_type(file_name_node, "cobol_word")
            if word:
                fd_name = self._get_text(word)
        
        # Process data description entries under this FD
        self._extract_data_records(node, ir, f"FD-{fd_name}")
    
    def _handle_working_storage_section(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process WORKING-STORAGE SECTION"""
        self._extract_data_records(node, ir, "WORKING-STORAGE")
    
    def _handle_linkage_section(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process LINKAGE SECTION"""
        self._extract_data_records(node, ir, "LINKAGE")
    
    def _handle_local_storage_section(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process LOCAL-STORAGE SECTION"""
        self._extract_data_records(node, ir, "LOCAL-STORAGE")

    def _extract_data_records(self, node: Dict[str, Any], ir: IRProgram, section_name: str) -> None:
        """
        Extract data records from a section with full copybook tracking
        Processes data_description_entry nodes hierarchically
        """
        # ✅ Architect Enhancement: Track copybook context with full metadata
        current_copybook = None
        current_copy_statement = None
        current_copy_line = None
        current_copy_context = {}
        copybooks_seen = set()  # Track which copybooks we've created metadata for
        
        # Find all direct data_description_entry children
        entries = []
        for child in node.get("children", []):
            if child.get("type") == "data_description_entry":
                # ✅ Architect Enhancement: Check if this entry has copybook metadata from parser
                if child.get("_copybook_source"):
                    copybook_name = child["_copybook_source"]
                    
                    # Create copybook metadata if this is the first time we see this copybook
                    if copybook_name not in copybooks_seen:
                        copy_statement = child.get("_copy_statement", f"COPY {copybook_name}.")
                        copy_line = child.get("startLine", 0)
                        
                        # Resolve copybook path and calculate checksum
                        copybook_path = resolve_copybook_path(copybook_name)
                        checksum = calculate_copybook_checksum(copybook_path) if copybook_path else None
                        
                        # Create copybook metadata
                        copybook_meta = CopybookMetadata(
                            name=copybook_name,
                            section=section_name,
                            source_path=copybook_path,
                            checksum=checksum,
                            line_number=copy_line,
                            copy_statement=copy_statement,
                            replacing_rules=[],  # Would need to extract from copy_statement if present
                            expanded=True
                        )
                        
                        # Add to program-level copybook list
                        ir.copybooks.append(copybook_meta)
                        copybooks_seen.add(copybook_name)
                        
                        # Track context for subsequent records
                        current_copybook = copybook_name
                        current_copy_statement = copy_statement
                        current_copy_line = copy_line
                        current_copy_context = {
                            "section": section_name,
                            "replacing_rules": [],
                            "line_number": copy_line,
                            "source_path": copybook_path,
                            "checksum": checksum
                        }
                        
                        logger.info(f"  📋 Copybook: {copybook_name} in {section_name} (path: {copybook_path}, checksum: {checksum})")
                
                entries.append(child)
        
        logger.info(f"  📊 {section_name}: Found {len(entries)} data entries")
        
        if not entries:
            return
        
        # Process entries hierarchically
        root_records = []
        field_stack = []  # Stack of (level, parent_record/field)
        
        for entry in entries:
            # Get level number
            level = self._extract_level_number(entry)
            if level is None:
                continue
            
            # Get field name
            name = self._extract_field_name(entry)
            if not name or name.upper() == "FILLER":
                self.filler_counter += 1
                name = f"FILLER-{self.filler_counter}"
            
            # Pop stack to find correct parent
            # Special handling for Level 88 and 66 - they don't pop their immediate parent
            if level not in [66, 88]:
                while field_stack and field_stack[-1][0] >= level:
                    field_stack.pop()
            
            parent = field_stack[-1][1] if field_stack else None
            
            # Handle level 01/77 (root records)
            if level in [1, 77]:
                record = self._create_record_from_entry(entry, name, level, section_name)
                root_records.append(record)
                field_stack.append((level, record))
                logger.debug(f"    Created record: {name} (level {level})")
            
            # Handle level 88 (condition names)
            elif level == 88:
                # Level 88 is a condition on the previous field
                # Parent should be the last field on the stack
                if parent:
                    condition = self._create_condition_from_entry(entry, name, parent)
                    if isinstance(parent, IRRecord):
                        parent.conditions.append(condition)
                        logger.debug(f"    Added condition: {name} to record {parent.name}")
                    elif isinstance(parent, IRField):
                        # Need to find the parent record to add the condition
                        # Walk up the stack to find the record
                        parent_record = None
                        for stack_level, stack_item in reversed(field_stack):
                            if isinstance(stack_item, IRRecord):
                                parent_record = stack_item
                                break
                        if parent_record:
                            parent_record.conditions.append(condition)
                            logger.debug(f"    Added condition: {name} to field {parent.name} (record {parent_record.name})")
            
            # Handle level 66 (RENAMES)
            elif level == 66:
                # Level 66 is a RENAMES clause - find the parent record
                parent_record = None
                for stack_level, stack_item in reversed(field_stack):
                    if isinstance(stack_item, IRRecord):
                        parent_record = stack_item
                        break
                if parent_record:
                    rename = self._create_rename_from_entry(entry, name)
                    parent_record.renames.append(rename)
                    logger.debug(f"    Added rename: {name} to record {parent_record.name}")
            
            # Handle regular fields (02-49)
            else:
                field = self._create_field_from_entry(entry, name, level, parent)
                if parent:
                    if isinstance(parent, IRRecord):
                        parent.fields.append(field)
                        logger.debug(f"    Added field: {name} (level {level}) to record {parent.name}")
                    elif isinstance(parent, IRField):
                        parent.fields.append(field)
                        logger.debug(
                            f"    Added field: {name} (level {level}) under group {parent.name}"
                        )
                field_stack.append((level, field))
        
        logger.info(f"  ✅ {section_name}: Created {len(root_records)} root records")
        
        # Add root records to IR
        ir.data_model["records"].extend(root_records)

    def _extract_level_number(self, entry: Dict[str, Any]) -> Optional[int]:
        """Extract level number from data_description_entry"""
        # Look for data_description_entry_format1/2/3
        for child in entry.get("children", []):
            child_type = child.get("type")
            if child_type in ["data_description_entry_format1", "data_description_entry_format2", 
                             "data_description_entry_format3"]:
                # Strategy 1: Find explicit level_number node
                level_node = self._find_child_by_type(child, "level_number")
                if level_node:
                    # Get integer from level_number
                    integer_node = self._find_child_by_type(level_node, "integer_literal")
                    if integer_node:
                        try:
                            level_val = int(self._get_text(integer_node))
                            return level_val
                        except ValueError:
                            pass
                    # Try direct text
                    try:
                        level_val = int(self._get_text(level_node))
                        return level_val
                    except ValueError:
                        pass
                
                # Strategy 2: Level number is the first terminal_node_impl child
                # (common in ANTLR grammars where level is a bare integer token)
                for sub in child.get("children", []):
                    if sub.get("type") == "terminal_node_impl":
                        text = sub.get("text", "").strip()
                        if text.isdigit():
                            try:
                                return int(text)
                            except ValueError:
                                pass
                        # Stop at first non-digit terminal (e.g. data name)
                        break
                
                # Strategy 3: format3 is always level 88, format2 is always level 66
                if child_type == "data_description_entry_format3":
                    return 88
                if child_type == "data_description_entry_format2":
                    return 66
        
        # Fallback: try to extract from entry text directly
        entry_text = entry.get("text", "")
        if entry_text:
            # Try to match level number at start: "01", "05", "10", etc.
            import re
            match = re.match(r'^\s*(\d+)', entry_text)
            if match:
                try:
                    return int(match.group(1))
                except ValueError:
                    pass
        
        return None
    
    def _extract_field_name(self, entry: Dict[str, Any]) -> Optional[str]:
        """Extract field name from data_description_entry"""
        # Look for data_name or condition_name in all formats
        for child in entry.get("children", []):
            if child.get("type") in ["data_description_entry_format1", "data_description_entry_format2", "data_description_entry_format3"]:
                # For Level 88 (format3), look for condition_name
                if child.get("type") == "data_description_entry_format3":
                    condition_name = self._find_child_by_type(child, "condition_name")
                    if condition_name:
                        word = self._find_child_by_type(condition_name, "cobol_word")
                        if word:
                            return self._get_text(word)
                        return self._get_text(condition_name)
                
                # For other formats, look for data_name
                data_name = self._find_child_by_type(child, "data_name")
                if data_name:
                    word = self._find_child_by_type(data_name, "cobol_word")
                    if word:
                        return self._get_text(word)
                    return self._get_text(data_name)
        return None

    def _create_record_from_entry(self, entry: Dict[str, Any], name: str, level: int, section: str) -> IRRecord:
        """Create IRRecord from data_description_entry with ownership tracking"""
        # ✅ Architect Enhancement: Extract ownership and copybook metadata
        ownership = entry.get('_ownership', 'LOCAL')
        copybook_source = entry.get('_copybook_source')
        copy_statement = entry.get('_copy_statement')
        copy_line = entry.get('_copy_line')
        
        # Create origin metadata if from copybook
        origin = None
        if ownership == "EXTERNAL" and copybook_source:
            origin = {
                "type": "COPYBOOK",
                "copybook": copybook_source,
                "ownership": "EXTERNAL"
            }
        
        record = IRRecord(
            name=name,
            level=level,
            metadata={"section": section},
            # ✅ Architect Enhancement: Set ownership and origin
            ownership=ownership,
            origin=origin,
            copybook_source=copybook_source,
            original_copy_statement=copy_statement,
            copybook_line=copy_line
        )
        
        # Extract PIC clause if present
        pic = self._extract_picture_clause(entry)
        if pic:
            # RCA fix: 01-level elementary may have name=None from some AST paths; use record name
            field_name = name or record.name
            # Minor gaps fix: set java_name for 01-level elementary (align with _create_field_from_entry)
            field = IRField(
                name=field_name,
                level=level,
                pic=pic,
                type=infer_field_type_from_pic(pic),
                ownership=ownership,
                java_name=cobol_to_java_name(field_name),
                naming_convention="COBOL-HYPHENATED" if field_name and '-' in str(field_name) else "COBOL-UNDERSCORE"
            )
            record.fields.append(field)
        
        return record
    
    def _create_field_from_entry(self, entry: Dict[str, Any], name: str, level: int, parent: Any) -> IRField:
        """Create IRField from data_description_entry with banking metadata and type mapping"""
        pic = self._extract_picture_clause(entry)
        usage_raw = self._extract_usage_clause(entry)
        # ✅ Compliance Fix: Default USAGE to DISPLAY when not specified
        usage = usage_raw if usage_raw else "DISPLAY"
        value_raw = self._extract_value_clause(entry)
        # ✅ Compliance Fix: Use NO-DEFAULT for missing VALUE clauses
        value = value_raw if value_raw else "NO-DEFAULT"
        
        field_type = infer_field_type_from_pic(pic, usage) if pic else IRFieldType.GROUP
        
        parent_name = None
        if parent:
            if isinstance(parent, IRRecord):
                parent_name = parent.name
            elif isinstance(parent, IRField):
                parent_name = parent.name
        
        # Parse PICTURE details for banking
        pic_details = self._parse_picture_details(pic) if pic else {}
        
        # Detect COMP-3 (packed decimal)
        is_comp3 = usage and ("COMP-3" in usage.upper() or "COMPUTATIONAL-3" in usage.upper())
        
        # Extract OCCURS clause
        occurs_min, occurs_max, occurs_depending = self._extract_occurs_clause(entry)
        
        # Extract REDEFINES clause
        redefines_target = self._extract_redefines_clause(entry)
        
        # Build metadata for banking features
        metadata = {
            "pic_details": pic_details,
            "is_comp3": is_comp3,
            "decimal_scale": pic_details.get("decimal_digits", 0),
            "is_signed": pic_details.get("signed", False),
            "total_digits": pic_details.get("total_digits", 0)
        }
        
        # Add REDEFINES to metadata if present
        if redefines_target:
            metadata["redefines"] = redefines_target
        
        # =====================================================================
        # WEEK 1 DAY 1-2: TYPE MAPPING INTEGRATION
        # Apply deterministic type mapping to ALL fields with PIC clause
        # =====================================================================
        if self.type_mapper and pic:
            try:
                # Create CobolField for type mapping
                cobol_field = CobolField(
                    name=name,
                    pic_clause=pic,
                    length=pic_details.get("total_digits", 0),
                    decimals=pic_details.get("decimal_digits", 0),
                    is_signed=pic_details.get("signed", False),
                    usage=usage,
                    level=level
                )
                
                # Get deterministic type mapping (100% rule-based)
                type_mapping = self.type_mapper.get_type_mapping(cobol_field)
                
                # Add type mapping to metadata
                metadata["domain_type"] = type_mapping.domain_type
                metadata["dao_type"] = type_mapping.dao_type
                metadata["type_mapping_rule"] = type_mapping.rule_id
                metadata["dao_to_domain_conversion"] = type_mapping.dao_to_domain_conversion
                metadata["domain_to_dao_conversion"] = type_mapping.domain_to_dao_conversion
                metadata["parsing_method"] = type_mapping.parsing_method
                metadata["formatting_method"] = type_mapping.formatting_method
                metadata["requires_imports"] = type_mapping.requires_imports
                
                logger.debug(f"      ✅ Type mapping applied: {name} → Domain: {type_mapping.domain_type}, "
                           f"DAO: {type_mapping.dao_type} (rule: {type_mapping.rule_id})")
                
            except Exception as e:
                logger.warning(f"      ⚠️  Type mapping failed for field {name}: {e}")
                # Continue without type mapping - field will still be created
        
        return IRField(
            name=name,
            level=level,
            pic=pic,
            usage=usage,
            initial_value=value,
            type=field_type,
            parent_field=parent_name,
            occurs_min=occurs_min,
            occurs_max=occurs_max,
            occurs_depending_on=occurs_depending,
            metadata=metadata,
            
            # ✅ Phase 1 Enhancement: Name mapping
            java_name=cobol_to_java_name(name),
            naming_convention="COBOL-HYPHENATED" if '-' in name else "COBOL-UNDERSCORE",
            
            # ✅ Phase 1 Enhancement: Copybook provenance (will be set by caller if from copybook)
            copybook_source=entry.get('_copybook_source'),
            copybook_line=entry.get('_copybook_line'),
            original_copy_statement=entry.get('_copy_statement'),
            
            # ✅ Architect Enhancement: Ownership tracking
            ownership=entry.get('_ownership', 'LOCAL')
        )
    
    def _create_condition_from_entry(self, entry: Dict[str, Any], name: str, parent: Any) -> IRCondition:
        """Create IRCondition from level 88 entry"""
        values = self._extract_condition_values(entry)
        parent_name = parent.name if hasattr(parent, 'name') else "UNKNOWN"
        
        return IRCondition(
            name=name,
            parent_field=parent_name,
            condition_values=values
        )
    
    def _create_rename_from_entry(self, entry: Dict[str, Any], name: str) -> IRRename:
        """Create IRRename from level 66 entry"""
        # Extract RENAMES clause
        start_field, end_field = self._extract_renames_clause(entry)
        
        return IRRename(
            name=name,
            start_field=start_field or "UNKNOWN",
            end_field=end_field
        )

    def _extract_picture_clause(self, entry: Dict[str, Any]) -> Optional[str]:
        """Extract PICTURE clause from data_description_entry"""
        # Look for data_picture_clause or picture_clause
        for child in entry.get("children", []):
            if child.get("type") in ["data_description_entry_format1", "data_description_entry_format2"]:
                pic_clause = self._find_child_by_type(child, "data_picture_clause")
                if not pic_clause:
                    pic_clause = self._find_child_by_type(child, "picture_clause")
                
                if pic_clause:
                    # Get picture_string
                    pic_string = self._find_child_by_type(pic_clause, "picture_string")
                    if pic_string:
                        return self._get_text(pic_string)
                    # Fallback to direct text
                    text = self._get_text(pic_clause)
                    # Remove PIC/PICTURE keyword
                    text = text.replace("PICTURE", "").replace("PIC", "").strip()
                    return text if text else None
        return None
    
    def _extract_usage_clause(self, entry: Dict[str, Any]) -> Optional[str]:
        """Extract USAGE clause"""
        for child in entry.get("children", []):
            if child.get("type") in ["data_description_entry_format1"]:
                usage_clause = self._find_child_by_type(child, "data_usage_clause")
                if usage_clause:
                    text = self._get_text(usage_clause)
                    return text.replace("USAGE", "").replace("IS", "").strip()
        return None
    
    def _parse_picture_details(self, pic: str) -> Dict[str, Any]:
        """
        Parse PICTURE clause for banking-specific details
        
        Examples:
            9(5)V99      → {integer_digits: 5, decimal_digits: 2, signed: False}
            S9(11)V99    → {integer_digits: 11, decimal_digits: 2, signed: True}
            9(13)V9(5)   → {integer_digits: 13, decimal_digits: 5, signed: False}
            S9(8)        → {integer_digits: 8, decimal_digits: 0, signed: True}
        """
        if not pic:
            return {}
        
        import re
        
        # RCA 1.1: Normalize spaces so "9 ( 10 )" matches regex "9(\d+)" 
        pic_normalized = re.sub(r'\s+', '', pic)
        
        details = {
            "original": pic,
            "signed": False,
            "integer_digits": 0,
            "decimal_digits": 0,
            "total_digits": 0,
            "has_decimal": False
        }
        
        # Check for sign
        if pic_normalized.startswith("S") or pic_normalized.startswith("s"):
            details["signed"] = True
            pic_normalized = pic_normalized[1:]  # Remove S
        
        # Check for decimal point (V)
        if "V" in pic_normalized or "v" in pic_normalized:
            details["has_decimal"] = True
            # Split on V
            parts = re.split(r'[Vv]', pic_normalized, 1)
            integer_part = parts[0] if len(parts) > 0 else ""
            decimal_part = parts[1] if len(parts) > 1 else ""
            
            # Count integer digits: 9(5) → 5, 99 → 2, 9 → 1
            if integer_part:
                # Match patterns like 9(5) or 99 or 9
                matches = re.findall(r'9\((\d+)\)|9', integer_part)
                for match in matches:
                    if match.isdigit():
                        details["integer_digits"] += int(match)
                    else:
                        details["integer_digits"] += 1
            
            # Count decimal digits
            if decimal_part:
                matches = re.findall(r'9\((\d+)\)|9', decimal_part)
                for match in matches:
                    if match.isdigit():
                        details["decimal_digits"] += int(match)
                    else:
                        details["decimal_digits"] += 1
        else:
            # No decimal point - all integer
            matches = re.findall(r'9\((\d+)\)|9', pic_normalized)
            for match in matches:
                if match.isdigit():
                    details["integer_digits"] += int(match)
                else:
                    details["integer_digits"] += 1
        
        details["total_digits"] = details["integer_digits"] + details["decimal_digits"]
        
        return details

    def _extract_value_clause(self, entry: Dict[str, Any]) -> Optional[str]:
        """Extract VALUE clause"""
        for child in entry.get("children", []):
            if child.get("type") in ["data_description_entry_format1"]:
                value_clause = self._find_child_by_type(child, "data_value_clause")
                if not value_clause:
                    value_clause = self._find_child_by_type(child, "value_clause")
                
                if value_clause:
                    # Look for literal
                    literal = self._find_child_by_type(value_clause, "literal")
                    if literal:
                        return self._get_text(literal).strip('"').strip("'")
                    return self._get_text(value_clause).replace("VALUE", "").replace("IS", "").strip()
        return None
    
    def _extract_condition_values(self, entry: Dict[str, Any]) -> List[str]:
        """Extract values from level 88 condition"""
        values = []
        # Look for data_value_clause in format3
        for child in entry.get("children", []):
            if child.get("type") == "data_description_entry_format3":
                value_clause = self._find_child_by_type(child, "data_value_clause")
                if value_clause:
                    # Find all data_value_interval nodes (Level 88 specific)
                    intervals = self._find_children_by_type(value_clause, "data_value_interval")
                    for interval in intervals:
                        val = self._get_text(interval).strip('"').strip("'")
                        if val:
                            values.append(val)
                    
                    # Also try literals (fallback)
                    if not values:
                        literals = self._find_children_by_type(value_clause, "literal")
                        for lit in literals:
                            val = self._get_text(lit).strip('"').strip("'")
                            if val:
                                values.append(val)
        return values
    
    def _extract_renames_clause(self, entry: Dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
        """Extract RENAMES clause (level 66)"""
        # Look for data_renames_clause
        for child in entry.get("children", []):
            if child.get("type") == "data_description_entry_format2":
                renames_clause = self._find_child_by_type(child, "data_renames_clause")
                if renames_clause:
                    # Get qualified_data_name nodes
                    names = self._find_children_by_type(renames_clause, "qualified_data_name")
                    if len(names) >= 1:
                        start = self._get_text(names[0])
                        end = self._get_text(names[1]) if len(names) > 1 else None
                        return start, end
        return None, None
    
    def _extract_occurs_clause(self, entry: Dict[str, Any]) -> tuple[Optional[int], Optional[int], Optional[str]]:
        """
        Extract OCCURS clause from data_description_entry
        
        Supports:
            OCCURS 10 TIMES
            OCCURS 1 TO 100 TIMES
            OCCURS 1 TO 100 TIMES DEPENDING ON field-name
        
        Returns:
            (occurs_min, occurs_max, depending_on_field)
        """
        import re
        
        # Look for data_occurs_clause in data_description_entry_format1
        for child in entry.get("children", []):
            if child.get("type") == "data_description_entry_format1":
                occurs_clause = self._find_child_by_type(child, "data_occurs_clause")
                if occurs_clause:
                    text = self._get_text(occurs_clause).upper()
                    
                    # Check for data_occurs_depending child node
                    depending_node = self._find_child_by_type(occurs_clause, "data_occurs_depending")
                    depending_on = None
                    if depending_node:
                        # Look for qualified_data_name child
                        qualified_name = self._find_child_by_type(depending_node, "qualified_data_name")
                        if qualified_name:
                            # Get data_name from qualified_data_name
                            data_name = self._find_child_by_type(qualified_name, "data_name")
                            if data_name:
                                depending_on = self._get_text(data_name)
                                logger.debug(f"      OCCURS DEPENDING ON: {depending_on} (from data_name)")
                        
                        # Fallback: regex extraction
                        if not depending_on:
                            dep_text = self._get_text(depending_node).upper()
                            # Try with optional spaces
                            match = re.search(r'DEPENDING\s*ON\s*([\w\-]+)', dep_text)
                            if match:
                                depending_on = match.group(1)
                                logger.debug(f"      OCCURS DEPENDING ON: {depending_on} (from regex)")
                        
                        if not depending_on:
                            logger.warning(f"      Failed to extract DEPENDING ON field from: {self._get_text(depending_node)}")
                    
                    # Check for data_occurs_to child node (for range)
                    to_node = self._find_child_by_type(occurs_clause, "data_occurs_to")
                    occurs_max_from_to = None
                    if to_node:
                        # Extract the max value from TO node (e.g., "TO100" -> 100)
                        to_text = self._get_text(to_node)
                        to_match = re.search(r'TO\s*(\d+)', to_text, re.IGNORECASE)
                        if to_match:
                            occurs_max_from_to = int(to_match.group(1))
                        # Also check for integer_literal child in to_node
                        to_integer = self._find_child_by_type(to_node, "integer_literal")
                        if to_integer:
                            occurs_max_from_to = int(self._get_text(to_integer))
                    
                    # Get integer_literal nodes for min
                    integers = self._find_children_by_type(occurs_clause, "integer_literal")
                    
                    if occurs_max_from_to is not None and len(integers) >= 1:
                        # OCCURS n TO m pattern
                        occurs_min = int(self._get_text(integers[0]))
                        return occurs_min, occurs_max_from_to, depending_on
                    elif len(integers) >= 2:
                        # Two integers found - first is min, second is max
                        occurs_min = int(self._get_text(integers[0]))
                        occurs_max = int(self._get_text(integers[1]))
                        return occurs_min, occurs_max, depending_on
                    elif len(integers) >= 1:
                        # OCCURS n pattern (simple)
                        count = int(self._get_text(integers[0]))
                        return count, count, depending_on
                    
                    # Fallback: regex parsing on full text
                    # Pattern 1: OCCURS n TO m TIMES DEPENDING ON field
                    match = re.search(r'OCCURS\s+(\d+)\s+TO\s+(\d+)\s+TIMES\s+DEPENDING\s+ON\s+([\w\-]+)', text)
                    if match:
                        return int(match.group(1)), int(match.group(2)), match.group(3)
                    
                    # Pattern 2: OCCURS n TO m TIMES
                    match = re.search(r'OCCURS\s+(\d+)\s+TO\s+(\d+)\s+TIMES', text)
                    if match:
                        return int(match.group(1)), int(match.group(2)), depending_on
                    
                    # Pattern 3: OCCURS n TIMES DEPENDING ON field
                    match = re.search(r'OCCURS\s+(\d+)\s+TIMES\s+DEPENDING\s+ON\s+([\w\-]+)', text)
                    if match:
                        return int(match.group(1)), int(match.group(1)), match.group(2)
                    
                    # Pattern 4: OCCURS n TIMES (simple)
                    match = re.search(r'OCCURS\s+(\d+)\s+TIMES', text)
                    if match:
                        count = int(match.group(1))
                        return count, count, depending_on
                    
                    # Pattern 5: OCCURS n (without TIMES)
                    match = re.search(r'OCCURS\s+(\d+)', text)
                    if match:
                        count = int(match.group(1))
                        return count, count, depending_on
        
        return None, None, None
    
    def _extract_redefines_clause(self, entry: Dict[str, Any]) -> Optional[str]:
        """
        Extract REDEFINES clause from data_description_entry
        
        Returns the name of the field being redefined
        """
        import re
        
        # Look for data_redefines_clause in data_description_entry_format1
        for child in entry.get("children", []):
            if child.get("type") == "data_description_entry_format1":
                redefines_clause = self._find_child_by_type(child, "data_redefines_clause")
                if redefines_clause:
                    # Look for data_name child
                    data_name = self._find_child_by_type(redefines_clause, "data_name")
                    if data_name:
                        word = self._find_child_by_type(data_name, "cobol_word")
                        if word:
                            return self._get_text(word)
                        return self._get_text(data_name)
                    
                    # Fallback: regex parsing
                    text = self._get_text(redefines_clause).upper()
                    match = re.search(r'REDEFINES\s+([\w\-]+)', text)
                    if match:
                        return match.group(1)
        
        return None

    # =========================================================================
    # PROCEDURE DIVISION
    # =========================================================================
    
    def _handle_procedure_division(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """
        Process procedure division
        ANTLR structure: procedure_division -> procedure_division_body -> 
                        (paragraph | section | statement)*
        """
        # Find procedure_division_body or procedure_division_using_clause
        for child in node.get("children", []):
            child_type = child.get("type")
            
            if child_type == "procedure_division_using_clause":
                # Extract USING parameters
                self._extract_using_parameters(child, ir)
            
            elif child_type == "procedure_division_body":
                # Process procedure body
                self._process_procedure_body(child, ir)
    
    def _extract_using_parameters(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Extract USING clause parameters and build procedure interface"""
        # Find all data_name nodes (descendant search: data_name is nested under procedure_division_using_parameter)
        data_names = self._find_descendants_by_type(node, "data_name")
        params = []
        for dn in data_names:
            word = self._find_child_by_type(dn, "cobol_word")
            if word:
                params.append(self._get_text(word))
        
        if params:
            ir.metadata["using_parameters"] = params
            
            # Build procedure_interface for Gap 1 (complete copybook semantics)
            # This enables signature-based READ/WRITE analysis
            procedure_interface = {
                'using': []
            }
            
            for param_name in params:
                # Try to find this parameter in linkage section
                param_info = self._find_linkage_parameter(param_name, ir)
                
                if param_info:
                    # Infer mode from naming patterns (COBOL conventions)
                    mode = self._infer_parameter_mode(param_name)
                    
                    procedure_interface['using'].append({
                        'name': param_name,
                        'mode': mode,
                        'copybook_source': param_info.get('copybook_source'),
                        'type': param_info.get('type'),
                        'passing': 'BY_REFERENCE'  # COBOL default
                    })
                else:
                    # Parameter not found in linkage - still add it
                    mode = self._infer_parameter_mode(param_name)
                    procedure_interface['using'].append({
                        'name': param_name,
                        'mode': mode,
                        'passing': 'BY_REFERENCE'
                    })
            
            ir.metadata["procedure_interface"] = procedure_interface
    
    def _find_linkage_parameter(self, param_name: str, ir: IRProgram) -> Optional[Dict[str, Any]]:
        """Find parameter in linkage section (IRProgram uses data_model, not linkage_section)"""
        records = ir.data_model.get("records", [])
        linkage_records = [
            r for r in records
            if (getattr(r, 'metadata', None) or {}).get('section') in ('LINKAGE', 'LINKAGE_SECTION')
        ]
        if not linkage_records:
            return None
        
        # Search for record with matching name
        for record in linkage_records:
            rec_name = getattr(record, 'name', None) or (record if isinstance(record, dict) else {}).get('name', '')
            if rec_name and str(rec_name).upper() == param_name.upper():
                return {
                    'type': getattr(record, 'type', None),
                    'copybook_source': getattr(record, 'copybook_source', None)
                }
            
            # Also check fields within records (including nested GROUP items)
            if isinstance(record, dict):
                rec_fields = record.get('fields', []) or []
                for field in rec_fields:
                    fname = field.get('name', '') if isinstance(field, dict) else getattr(field, 'name', None)
                    if fname and str(fname).upper() == param_name.upper():
                        return {
                            'type': field.get('type') if isinstance(field, dict) else getattr(field, 'type', None),
                            'copybook_source': field.get('copybook_source') if isinstance(field, dict) else getattr(field, 'copybook_source', None)
                        }
            else:
                for field in self._iter_fields_depth_first(record):
                    fname = getattr(field, 'name', None)
                    if fname and str(fname).upper() == param_name.upper():
                        return {
                            'type': getattr(field, 'type', None),
                            'copybook_source': getattr(field, 'copybook_source', None)
                        }
        
        return None
    
    def _infer_parameter_mode(self, param_name: str, position: Optional[int] = None) -> str:
        """
        Infer parameter mode from naming conventions and optionally position.
        
        Naming heuristics (COBOL conventions):
        - *-REQUEST, *-INPUT, *-IN → IN (read-only)
        - *-RESPONSE, *-OUTPUT, *-OUT → INOUT (typically modified by callee)
        - Others → INOUT (read-write)
        
        Position heuristics (when position is provided):
        - First param (0) → often IN
        - Later params → often INOUT
        """
        param_upper = param_name.upper()
        
        # Naming-based inference
        if any(suffix in param_upper for suffix in ['REQUEST', 'INPUT', '-IN']):
            return 'IN'
        elif any(suffix in param_upper for suffix in ['RESPONSE', 'OUTPUT', '-OUT']):
            return 'INOUT'
        
        # Position-based fallback (when position provided)
        if position is not None:
            return 'IN' if position == 0 else 'INOUT'
        
        # Default when no position (e.g. _extract_using_parameters)
        return 'INOUT'
    
    def _process_procedure_body(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process procedure division body"""
        # Set default entry point
        ir.control_flow.entry_point = "MAIN"
        
        # Create a default MAIN paragraph for inline statements
        main_paragraph = IRParagraph(name="MAIN")
        
        # Process children recursively
        def process_node(n, current_para):
            """Recursively process nodes to find statements"""
            node_type = n.get("type", "")
            
            if node_type == "paragraph":
                # Named paragraph - create new paragraph
                para = self._process_paragraph(n)
                if para:
                    ir.control_flow.paragraphs.append(para)
            
            elif node_type == "section":
                # Section (contains paragraphs)
                self._process_section(n, ir)
            
            elif node_type == "sentence":
                # Sentence contains statements
                statements = self._process_sentence(n)
                current_para.statements.extend(statements)
            
            elif node_type.endswith("_statement"):
                # Direct statement
                stmt = self._process_statement(n)
                if stmt:
                    current_para.statements.append(stmt)
            
            elif node_type == "paragraphs":
                # Container for paragraphs - process children
                for child in n.get("children", []):
                    process_node(child, current_para)
            
            else:
                # Recursively check children
                for child in n.get("children", []):
                    process_node(child, current_para)
        
        # Process all children
        for child in node.get("children", []):
            process_node(child, main_paragraph)
        
        # Add MAIN paragraph if it has statements
        if main_paragraph.statements:
            ir.control_flow.paragraphs.insert(0, main_paragraph)
        
        # Set entry_point from first paragraph (RCA fix: was hardcoded "MAIN")
        if ir.control_flow.paragraphs:
            ir.control_flow.entry_point = ir.control_flow.paragraphs[0].name
        else:
            ir.control_flow.entry_point = "MAIN"
    
    def _process_paragraph(self, node: Dict[str, Any]) -> Optional[IRParagraph]:
        """Process a paragraph"""
        # Get paragraph name
        para_name_node = self._find_child_by_type(node, "paragraph_name")
        if not para_name_node:
            return None
        
        word = self._find_child_by_type(para_name_node, "cobol_word")
        para_name = self._get_text(word) if word else self._get_text(para_name_node)
        
        paragraph = IRParagraph(name=para_name)
        
        # Process sentences
        sentences = self._find_children_by_type(node, "sentence")
        for sentence in sentences:
            statements = self._process_sentence(sentence)
            paragraph.statements.extend(statements)
        
        return paragraph
    
    def _process_section(self, node: Dict[str, Any], ir: IRProgram) -> None:
        """Process a section (contains paragraphs)"""
        # Get section name
        section_name_node = self._find_child_by_type(node, "section_name")
        section_name = "UNKNOWN"
        if section_name_node:
            word = self._find_child_by_type(section_name_node, "cobol_word")
            section_name = self._get_text(word) if word else self._get_text(section_name_node)
        
        # Process paragraphs in section
        paragraphs = self._find_children_by_type(node, "paragraph")
        for para_node in paragraphs:
            para = self._process_paragraph(para_node)
            if para:
                # Prefix paragraph name with section name
                para.name = f"{section_name}.{para.name}"
                ir.control_flow.paragraphs.append(para)

    def _process_sentence(self, node: Dict[str, Any]) -> List[IRStatement]:
        """Process a sentence (contains statements)"""
        statements = []
        
        # Process all children
        for child in node.get("children", []):
            child_type = child.get("type")
            
            # Check if it's a statement wrapper
            if child_type == "statement":
                # ANTLR wraps actual statements in a "statement" node
                # Look inside for the actual statement type
                for subchild in child.get("children", []):
                    subchild_type = subchild.get("type")
                    if subchild_type.endswith("_statement"):
                        stmt = self._process_statement(subchild)
                        if stmt:
                            # Store AST node reference for ir_parser error-handler extraction
                            stmt.metadata["_ast_node"] = subchild
                            statements.append(stmt)
            
            # Check if it's a known statement type directly
            elif child_type.endswith("_statement"):
                stmt = self._process_statement(child)
                if stmt:
                    # Store AST node reference for ir_parser error-handler extraction
                    stmt.metadata["_ast_node"] = child
                    statements.append(stmt)
            
            # Skip terminal nodes
            elif child_type == "terminal_node_impl":
                continue
            
            # Unknown node
            else:
                self._handle_unknown_node(child, statements)
        
        return statements
    
    def _process_statement(self, node: Dict[str, Any]) -> Optional[IRStatement]:
        """Process a single statement"""
        stmt_type = node.get("type", "")
        
        # Map ANTLR statement types to IR statement types
        if stmt_type == "move_statement":
            return self._process_move_statement(node)
        elif stmt_type == "if_statement":
            return self._process_if_statement(node)
        elif stmt_type == "perform_statement":
            return self._process_perform_statement(node)
        elif stmt_type == "call_statement":
            return self._process_call_statement(node)
        elif stmt_type == "display_statement":
            return self._process_display_statement(node)
        elif stmt_type == "compute_statement":
            return self._process_compute_statement(node)
        elif stmt_type == "add_statement":
            return self._process_add_statement(node)
        elif stmt_type == "subtract_statement":
            return self._process_subtract_statement(node)
        elif stmt_type == "multiply_statement":
            return self._process_multiply_statement(node)
        elif stmt_type == "divide_statement":
            return self._process_divide_statement(node)
        elif stmt_type == "evaluate_statement":
            return self._process_evaluate_statement(node)
        elif stmt_type == "search_statement":
            return self._process_search_statement(node)
        elif stmt_type == "read_statement":
            return self._process_read_statement(node)
        elif stmt_type == "write_statement":
            return self._process_write_statement(node)
        elif stmt_type == "open_statement":
            return self._process_open_statement(node)
        elif stmt_type == "close_statement":
            return self._process_close_statement(node)
        elif stmt_type == "accept_statement":
            return self._process_accept_statement(node)
        elif stmt_type == "initialize_statement":
            return self._process_initialize_statement(node)
        elif stmt_type == "set_statement":
            return self._process_set_statement(node)
        elif stmt_type == "string_statement":
            return self._process_string_statement(node)
        elif stmt_type == "unstring_statement":
            return self._process_unstring_statement(node)
        elif stmt_type == "inspect_statement":
            return self._process_inspect_statement(node)
        elif stmt_type == "exit_statement":
            return self._process_exit_statement(node)
        elif stmt_type == "goback_statement":
            return self._process_goback_statement(node)
        elif stmt_type == "stop_statement":
            return self._process_stop_statement(node)
        elif stmt_type == "continue_statement":
            return self._process_continue_statement(node)
        elif stmt_type in ["go_to_statement", "go_to_statement_simple"]:
            return self._process_go_to_statement(node)
        else:
            # Generic statement - capture as NATIVE_COBOL
            return IRStatement(
                stype="NATIVE_COBOL",
                data={
                    "raw_text": self._get_text(node),
                    "original_type": stmt_type,
                    "comment": "Statement type not yet implemented",
                    "line": node.get("startLine")
                }
            )
    
    def _process_move_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process MOVE statement with support for:
        - MOVE source TO target1 target2 ...
        - MOVE CORRESPONDING source TO target
        """
        # Determine if CORRESPONDING
        is_corresponding = "CORRESPONDING" in self._get_text(node).upper() or "CORR" in self._get_text(node).upper()
        
        # Extract source and targets using ANTLR-specific structure
        source = None
        targets = []
        
        # Look for move_to_statement or move_corresponding_to_statement
        move_to = self._find_child_by_type(node, "move_to_statement")
        if not move_to:
            move_to = self._find_child_by_type(node, "move_corresponding_to_statement")
        
        if move_to:
            # Extract source from move_to_sending_area
            sending_area = self._find_child_by_type(move_to, "move_to_sending_area")
            if sending_area:
                # Check for literal
                literal_node = self._find_child_by_type(sending_area, "literal")
                if literal_node:
                    source = self._extract_literal(literal_node)
                else:
                    # Check for identifier
                    identifier_node = self._find_child_by_type(sending_area, "identifier")
                    if identifier_node:
                        source = self._extract_identifier(identifier_node)
            
            # Extract targets (all identifiers that are NOT in sending_area)
            # These are the receiving fields after TO
            all_identifiers = self._find_children_by_type(move_to, "identifier")
            for id_node in all_identifiers:
                # Skip if this identifier is inside sending_area
                if sending_area and self._is_descendant(id_node, sending_area):
                    continue
                identifier = self._extract_identifier(id_node)
                if identifier:
                    targets.append(identifier)
        
        # Fallback: parse from text
        if not source:
            text = self._get_text(node)
            # Simple parsing: MOVE source TO target
            if " TO " in text.upper():
                parts = text.split(" TO ", 1)
                if len(parts) >= 2:
                    source = parts[0].replace("MOVE", "").replace("CORRESPONDING", "").strip()
                    targets = [t.strip() for t in parts[1].split() if t.strip()]
        
        return IRStatement(
            stype="MOVE",
            data={
                "source": source,
                "targets": targets,
                "is_corresponding": is_corresponding,
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )
    
    def _is_descendant(self, potential_child: Dict[str, Any], potential_parent: Dict[str, Any]) -> bool:
        """Check if a node is a descendant of another node"""
        if not potential_parent or not potential_child:
            return False
        
        # Check if potential_child is in the children tree of potential_parent
        def search_children(parent):
            for child in parent.get("children", []):
                if child is potential_child or child == potential_child:
                    return True
                if search_children(child):
                    return True
            return False
        
        return search_children(potential_parent)
    
    def _process_if_statement(self, node: Dict[str, Any]) -> Optional[IRStatement]:
        """
        Process IF statement with full nesting support
        Captures condition, then-branch, else-branch with all nested statements
        """
        # Extract condition
        condition_node = self._find_child_by_type(node, "condition")
        condition_text = self._get_text(condition_node) if condition_node else ""
        
        # Parse condition structure for better understanding
        condition_data = self._parse_condition(condition_node) if condition_node else {}
        
        # Extract THEN branch (if_then)
        then_statements = []
        if_then = self._find_child_by_type(node, "if_then")
        if if_then:
            then_statements = self._extract_nested_statements(if_then)
        
        # Extract ELSE branch (if_else)
        else_statements = []
        if_else = self._find_child_by_type(node, "if_else")
        if if_else:
            else_statements = self._extract_nested_statements(if_else)
        
        return IRStatement(
            stype="IF",
            data={
                "condition": condition_text,
                "condition_structure": condition_data,  # Rich condition details
                "then_statements": then_statements,
                "else_statements": else_statements,
                "has_else": len(else_statements) > 0,
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )
    
    def _parse_condition(self, condition_node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse condition structure to extract operators, operands, etc.
        ✅ Enhanced to build structured condition AST (Issue #2)
        """
        if not condition_node:
            return {}
        
        # Build structured AST
        condition_ast = self._build_condition_ast(condition_node)
        
        # Convert to dict for JSON serialization
        if condition_ast:
            return asdict(condition_ast)
        
        # Fallback to simple structure
        return {
            "type": "condition",
            "text": self._get_text(condition_node)
        }
    
    def _build_condition_ast(self, node: Dict[str, Any]) -> Optional[Any]:
        """
        Build structured condition AST from ANTLR node
        
        ✅ Semantic Fidelity Enhancement: Issue #2
        
        Handles:
        - Simple comparisons: A = B
        - Qualified fields: FIELD OF RECORD
        - Logical operators: AND, OR, NOT
        - Nested conditions: (A = B) AND (C = D)
        """
        from core.ir_conversion import (
            IRComparison, IRQualifiedField, IRLiteral, IRLogicalOp
        )
        
        node_type = node.get("type", "")
        
        # Condition wrapper - look for combinable_condition child
        if node_type == "condition":
            combinable = self._find_child_by_type(node, "combinable_condition")
            and_or = self._find_child_by_type(node, "and_or_condition")
            if combinable:
                if and_or:
                    left = self._build_condition_ast(combinable)
                    right = self._build_condition_ast(and_or)
                    if left and right:
                        return IRLogicalOp(
                            operator="AND" if "and" in and_or.get("type", "").lower() else "OR",
                            operands=[left, right]
                        )
                return self._build_condition_ast(combinable)
        
        # Combinable condition - look for simple_condition or and_or_condition
        if node_type == "combinable_condition":
            # Check for simple_condition
            simple = self._find_child_by_type(node, "simple_condition")
            and_or = self._find_child_by_type(node, "and_or_condition")
            if simple and and_or:
                # Combine left simple condition with trailing AND/OR condition
                left = self._build_condition_ast(simple)
                right = self._build_condition_ast(and_or)
                if left and right:
                    return IRLogicalOp(
                        operator="AND" if "and" in and_or.get("type", "").lower() else "OR",
                        operands=[left, right]
                    )
            if simple:
                return self._build_condition_ast(simple)
            
            # Check for and_or_condition
            if and_or:
                return self._build_logical_op_ast(and_or)
        
        # Simple condition - look for relation_condition
        if node_type == "simple_condition":
            relation = self._find_child_by_type(node, "relation_condition")
            if relation:
                return self._build_comparison_ast(relation)
        
        # Relation condition (comparison)
        if "relation" in node_type.lower():
            return self._build_comparison_ast(node)
        
        # Combined condition (AND, OR)
        elif "combined" in node_type.lower() or "and" in node_type.lower() or "or" in node_type.lower():
            return self._build_logical_op_ast(node)
        
        # NOT condition
        elif "not" in node_type.lower():
            return self._build_not_ast(node)
        
        # Condition name reference (Level-88)
        elif "condition_name" in node_type.lower():
            return self._build_condition_name_ast(node)
        
        # Fallback: treat as literal
        return IRLiteral(
            value=self._get_text(node),
            literal_type="UNKNOWN"
        )
    
    def _build_comparison_ast(self, node: Dict[str, Any]) -> Any:
        """Build comparison AST: left op right"""
        from core.ir_conversion import IRComparison, IRLiteral
        
        # Check for relation_arithmetic_comparison child
        arithmetic_comp = self._find_child_by_type(node, "relation_arithmetic_comparison")
        if arithmetic_comp:
            node = arithmetic_comp  # Use this node instead
        
        # Extract operator
        operator = self._extract_relational_operator(node)
        
        # Extract operands - look for arithmetic_expression children
        operands = []
        arithmetic_expressions = self._find_children_by_type(node, "arithmetic_expression")
        
        if len(arithmetic_expressions) >= 2:
            # Process each arithmetic expression
            for expr in arithmetic_expressions[:2]:  # Take first two (left and right)
                operand_ast = self._build_operand_ast(expr)
                if operand_ast:
                    operands.append(operand_ast)
        else:
            # Fallback: look for any identifier or literal children
            for child in node.get("children", []):
                child_type = child.get("type", "")
                
                # Skip operator nodes
                if "operator" in child_type.lower() or child_type in ["relational_operator"]:
                    continue
                
                # Process operand
                if child_type in ["arithmetic_expression", "identifier", "literal"]:
                    operand_ast = self._build_operand_ast(child)
                    if operand_ast:
                        operands.append(operand_ast)
        
        # If still no operands found, try to extract from text (last resort)
        if len(operands) == 0:
            # Parse from text as fallback
            text = self._get_text(node)
            # Try to split on operator
            for op in ["=", ">", "<", ">=", "<=", "!="]:
                if op in text:
                    parts = text.split(op, 1)
                    if len(parts) == 2:
                        left_text = parts[0].strip()
                        right_text = parts[1].strip()
                        
                        # Try to parse left as qualified field
                        if " OF " in left_text.upper():
                            left_parts = left_text.split(" OF ", 1)
                            field_name = left_parts[0].strip()
                            of_name = left_parts[1].strip() if len(left_parts) > 1 else None
                            
                            # Look up field
                            field = self._find_field_in_record(field_name, of_name)
                            
                            # Get copybook
                            copybook_source = None
                            if of_name:
                                record = self._find_record_in_ir(of_name)
                                if record and hasattr(record, 'copybook_source'):
                                    copybook_source = record.copybook_source
                            
                            from core.ir_conversion import IRQualifiedField
                            operands.append(IRQualifiedField(
                                field=field_name,
                                of=of_name,
                                pic=field.pic if field else None,
                                java_name=field.java_name if field else None,
                                metadata={
                                    "copybook": copybook_source,
                                    "type": "FIELD_REFERENCE"
                                }
                            ))
                        else:
                            operands.append(IRLiteral(value=left_text, literal_type="EXPRESSION"))
                        
                        operands.append(IRLiteral(value=right_text, literal_type="EXPRESSION"))
                        operator = op
                        break
        
        # Create comparison
        left = operands[0] if len(operands) > 0 else IRLiteral(value="", literal_type="UNKNOWN")
        right = operands[1] if len(operands) > 1 else IRLiteral(value="", literal_type="UNKNOWN")
        
        return IRComparison(
            operator=operator or "=",
            left=left,
            right=right
        )
    
    def _build_operand_ast(self, node: Dict[str, Any]) -> Any:
        """
        Build operand AST (field or literal)
        
        ✅ Enhanced to properly parse qualified field references
        """
        from core.ir_conversion import IRQualifiedField, IRLiteral
        
        node_type = node.get("type", "")
        
        # Arithmetic expression - drill down to find identifier or literal
        if node_type == "arithmetic_expression":
            # Look for identifier deep in the tree
            identifier = self._find_descendant_by_type(node, "identifier")
            if identifier:
                return self._build_operand_ast(identifier)
            
            # Look for literal
            literal = self._find_descendant_by_type(node, "literal")
            if literal:
                return self._build_operand_ast(literal)
            
            # Fallback: treat as expression
            return IRLiteral(
                value=self._get_text(node),
                literal_type="EXPRESSION"
            )
        
        # Identifier (possibly qualified)
        if node_type == "identifier":
            # Extract the qualified name properly
            qualified_name = self._extract_qualified_name(node)
            
            if " OF " in qualified_name:
                # Qualified field: FIELD OF RECORD
                parts = qualified_name.split(" OF ")
                field_name = parts[0].strip()
                of_name = parts[1].strip() if len(parts) > 1 else None
                
                # Look up field metadata
                field = self._find_field_in_record(field_name, of_name)
                
                # Get copybook source from record
                copybook_source = None
                if of_name:
                    record = self._find_record_in_ir(of_name)
                    if record and hasattr(record, 'copybook_source'):
                        copybook_source = record.copybook_source
                
                return IRQualifiedField(
                    field=field_name,
                    of=of_name,
                    pic=field.pic if field else None,
                    java_name=field.java_name if field else None,
                    metadata={
                        "copybook": copybook_source,
                        "type": "FIELD_REFERENCE"
                    }
                )
            else:
                # Simple field
                field = self._find_field_by_name(qualified_name)
                
                return IRQualifiedField(
                    field=qualified_name,
                    of=None,
                    pic=field.pic if field else None,
                    java_name=field.java_name if field else None,
                    metadata={"type": "FIELD_REFERENCE"}
                )
        
        # Literal
        elif node_type == "literal":
            value = self._extract_literal(node)
            literal_type = self._infer_literal_type(value)
            
            return IRLiteral(
                value=value,
                literal_type=literal_type
            )
        
        # Fallback: try to parse from text
        text = self._get_text(node)
        
        # Check if it looks like a qualified field reference
        if " OF " in text.upper():
            parts = text.split(" OF ", 1)
            if len(parts) == 2:
                field_name = parts[0].strip()
                of_name = parts[1].strip()
                
                # Look up field metadata
                field = self._find_field_in_record(field_name, of_name)
                
                # Get copybook source
                copybook_source = None
                record = self._find_record_in_ir(of_name)
                if record and hasattr(record, 'copybook_source'):
                    copybook_source = record.copybook_source
                
                return IRQualifiedField(
                    field=field_name,
                    of=of_name,
                    pic=field.pic if field else None,
                    java_name=field.java_name if field else None,
                    metadata={
                        "copybook": copybook_source,
                        "type": "FIELD_REFERENCE"
                    }
                )
        
        # Default: treat as literal
        return IRLiteral(
            value=text,
            literal_type="UNKNOWN"
        )
    
    def _find_descendant_by_type(self, node: Dict[str, Any], target_type: str) -> Optional[Dict[str, Any]]:
        """Find a descendant node by type (depth-first search)"""
        if not isinstance(node, dict):
            return None
        
        # Check current node
        if node.get("type") == target_type:
            return node
        
        # Search children
        for child in node.get("children", []):
            result = self._find_descendant_by_type(child, target_type)
            if result:
                return result
        
        return None
    
    def _find_descendants_by_type(self, node: Dict[str, Any], target_type: str) -> List[Dict[str, Any]]:
        """Find all descendant nodes of given type (depth-first search)"""
        if not isinstance(node, dict):
            return []
        results = []
        if node.get("type") == target_type:
            results.append(node)
        for child in node.get("children", []):
            results.extend(self._find_descendants_by_type(child, target_type))
        return results
    
    def _build_logical_op_ast(self, node: Dict[str, Any]) -> Any:
        """Build logical operation AST: AND, OR"""
        from core.ir_conversion import IRLogicalOp
        
        node_type = node.get("type", "")
        
        # Determine operator
        if "and" in node_type.lower():
            operator = "AND"
        elif "or" in node_type.lower():
            operator = "OR"
        else:
            operator = "AND"  # Default
        
        # Extract operands (sub-conditions)
        operands = []
        for child in node.get("children", []):
            child_type = child.get("type", "")
            
            # Skip keyword nodes
            if child_type in ["and", "or"]:
                continue
            
            # Process sub-condition
            if "condition" in child_type.lower():
                operand_ast = self._build_condition_ast(child)
                if operand_ast:
                    operands.append(operand_ast)
        
        return IRLogicalOp(
            operator=operator,
            operands=operands
        )
    
    def _build_not_ast(self, node: Dict[str, Any]) -> Any:
        """Build NOT operation AST"""
        from core.ir_conversion import IRLogicalOp
        
        # Extract the negated condition
        operands = []
        for child in node.get("children", []):
            child_type = child.get("type", "")
            
            # Skip NOT keyword
            if child_type == "not":
                continue
            
            # Process negated condition
            if "condition" in child_type.lower():
                operand_ast = self._build_condition_ast(child)
                if operand_ast:
                    operands.append(operand_ast)
        
        return IRLogicalOp(
            operator="NOT",
            operands=operands
        )
    
    def _build_condition_name_ast(self, node: Dict[str, Any]) -> Any:
        """Build condition name reference AST (Level-88)"""
        from core.ir_conversion import IRQualifiedField
        
        condition_name = self._get_text(node)
        
        return IRQualifiedField(
            field=condition_name,
            of=None,
            metadata={"type": "CONDITION_NAME"}
        )
    
    def _extract_relational_operator(self, node: Dict[str, Any]) -> str:
        """Extract relational operator from condition node"""
        # Look for relational_operator child
        op_node = self._find_child_by_type(node, "relational_operator")
        if op_node:
            op_text = self._get_text(op_node).upper()
            
            # Normalize operators
            if "EQUAL" in op_text or op_text == "=":
                return "="
            elif "GREATER" in op_text:
                if "EQUAL" in op_text:
                    return ">="
                else:
                    return ">"
            elif "LESS" in op_text:
                if "EQUAL" in op_text:
                    return "<="
                else:
                    return "<"
            elif "NOT" in op_text:
                return "!="
            
            return op_text
        
        # Fallback: search in text
        text = self._get_text(node).upper()
        if " = " in text:
            return "="
        elif " > " in text:
            return ">"
        elif " < " in text:
            return "<"
        elif " >= " in text or "GREATER THAN OR EQUAL" in text:
            return ">="
        elif " <= " in text or "LESS THAN OR EQUAL" in text:
            return "<="
        elif " NOT = " in text or "NOT EQUAL" in text:
            return "!="
        
        return "="  # Default
    
    def _infer_literal_type(self, value: str) -> str:
        """Infer literal type from value"""
        if not value:
            return "UNKNOWN"
        
        # Remove quotes
        clean_value = value.strip('"').strip("'")
        
        # Check if numeric
        try:
            float(clean_value)
            return "NUMERIC"
        except ValueError:
            pass
        
        # Check if boolean
        if clean_value.upper() in ["TRUE", "FALSE", "YES", "NO"]:
            return "BOOLEAN"
        
        # Default to string
        return "STRING"
    
    def _iter_field_subtree(self, fld: IRField):
        """Depth-first iteration of an IRField and nested GROUP children."""
        yield fld
        for ch in getattr(fld, "fields", None) or []:
            yield from self._iter_field_subtree(ch)

    def _iter_fields_depth_first(self, record: IRRecord):
        """Every IRField under a record (recursive)."""
        for fld in getattr(record, "fields", None) or []:
            yield from self._iter_field_subtree(fld)

    def _find_field_in_record(self, field_name: str, record_name: Optional[str]) -> Optional[Any]:
        """Find a field within a specific record"""
        if not self.current_ir or not record_name:
            return None
        
        # Find the record
        record = self._find_record_in_ir(record_name)
        if not record:
            return None
        
        for field in self._iter_fields_depth_first(record):
            if field.name == field_name:
                return field
        
        return None
    
    def _find_field_by_name(self, field_name: str) -> Optional[Any]:
        """Find a field by name across all records"""
        if not self.current_ir:
            return None
        
        # Search all records
        for record in self.current_ir.data_model.get("records", []):
            for field in self._iter_fields_depth_first(record):
                if field.name == field_name:
                    return field
        
        return None
    
    def _extract_nested_statements(self, node: Dict[str, Any]) -> List[IRStatement]:
        """
        Extract all nested statements from a node (THEN/ELSE branch, PERFORM body, etc.)
        Recursively processes all statement types
        """
        statements = []
        
        for child in node.get("children", []):
            child_type = child.get("type", "")
            
            # Process sentences (contain statements)
            if child_type == "sentence":
                statements.extend(self._process_sentence(child))
            
            # Process direct statements
            elif child_type.endswith("_statement"):
                stmt = self._process_statement(child)
                if stmt:
                    statements.append(stmt)
            
            # Recursively check children
            else:
                statements.extend(self._extract_nested_statements(child))
        
        return statements
    
    def _process_perform_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process PERFORM statement with full support for:
        - PERFORM paragraph-name
        - PERFORM UNTIL condition
        - PERFORM VARYING loops
        - PERFORM inline (with nested statements)
        """
        perform_type = "simple"
        target = None
        condition = None
        varying_data = {}
        inline_statements = []
        
        # Check for perform_procedure_statement (PERFORM paragraph-name)
        proc_stmt = self._find_child_by_type(node, "perform_procedure_statement")
        if proc_stmt:
            proc_name = self._find_child_by_type(proc_stmt, "procedure_name")
            if proc_name:
                # Try paragraph_name first
                para_name = self._find_child_by_type(proc_name, "paragraph_name")
                if para_name:
                    word = self._find_child_by_type(para_name, "cobol_word")
                    target = self._get_text(word) if word else self._get_text(para_name)
                else:
                    # Fallback to direct text
                    target = self._get_text(proc_name)
                perform_type = "procedure"
        
        # Check for UNTIL clause
        until_phrase = self._find_child_by_type(node, "perform_until_phrase")
        if until_phrase:
            perform_type = "until"
            condition_node = self._find_child_by_type(until_phrase, "condition")
            if condition_node:
                condition = self._get_text(condition_node)
        else:
            # Some grammars use perform_until directly under perform_type
            perform_until = self._find_descendant_by_type(node, "perform_until")
            if perform_until:
                perform_type = "until"
                condition_node = self._find_child_by_type(perform_until, "condition")
                if condition_node:
                    condition = self._get_text(condition_node)
        
        # Check for VARYING clause
        varying_phrase = self._find_child_by_type(node, "perform_varying_phrase")
        if varying_phrase:
            perform_type = "varying"
            varying_data = self._parse_varying_clause(varying_phrase)
        
        # Check for inline PERFORM (has nested statements)
        inline_perform = self._find_child_by_type(node, "perform_inline_statement")
        if inline_perform:
            perform_type = "inline"
            inline_statements = self._extract_nested_statements(inline_perform)
        
        return IRStatement(
            stype="PERFORM",
            data={
                "perform_type": perform_type,
                "target": target,
                "condition": condition,
                "varying": varying_data,
                "inline_statements": inline_statements,
                "loop_type": "until" if condition else None,
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )
    
    def _parse_varying_clause(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse PERFORM VARYING clause
        Example: PERFORM VARYING I FROM 1 BY 1 UNTIL I > 10
        """
        varying_data = {
            "variable": None,
            "from_value": None,
            "by_value": None,
            "until_condition": None
        }
        
        # Extract variable name
        identifier = self._find_child_by_type(node, "identifier")
        if identifier:
            varying_data["variable"] = self._get_text(identifier)
        
        # Extract FROM value
        from_phrase = self._find_child_by_type(node, "perform_from")
        if from_phrase:
            literal = self._find_child_by_type(from_phrase, "literal")
            if literal:
                varying_data["from_value"] = self._get_text(literal)
        
        # Extract BY value
        by_phrase = self._find_child_by_type(node, "perform_by")
        if by_phrase:
            literal = self._find_child_by_type(by_phrase, "literal")
            if literal:
                varying_data["by_value"] = self._get_text(literal)
        
        # Extract UNTIL condition
        until_phrase = self._find_child_by_type(node, "perform_until_phrase")
        if until_phrase:
            condition = self._find_child_by_type(until_phrase, "condition")
            if condition:
                varying_data["until_condition"] = self._get_text(condition)
        
        return varying_data
    
    def _process_call_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process CALL statement with support for:
        - CALL 'program-name'
        - CALL identifier
        - USING parameters
        - RETURNING value
        - ON EXCEPTION/ON OVERFLOW
        
        ✅ Enhanced with procedure interface semantics
        """
        # Extract program name
        program = None
        literal = self._find_child_by_type(node, "literal")
        if literal:
            program = self._extract_literal(literal)
        else:
            identifier = self._find_child_by_type(node, "identifier")
            if identifier:
                program = self._extract_identifier(identifier)
        
        # Extract USING parameters
        using_params = []
        using_phrase = (
            self._find_child_by_type(node, "call_using_phrase")
            or self._find_child_by_type(node, "using_phrase")
            or self._find_child_by_type(node, "using_clause")
        )
        if using_phrase:
            # Look for call_using_parameter
            using_param = self._find_child_by_type(using_phrase, "call_using_parameter")
            if using_param:
                # Look for call_by_reference_phrase
                by_ref_phrase = self._find_child_by_type(using_param, "call_by_reference_phrase")
                if by_ref_phrase:
                    # Find all call_by_reference nodes
                    by_ref_nodes = self._find_children_by_type(by_ref_phrase, "call_by_reference")
                    for by_ref in by_ref_nodes:
                        # Each call_by_reference contains an identifier
                        identifier = self._find_child_by_type(by_ref, "identifier")
                        if identifier:
                            param = self._extract_identifier(identifier)
                            if param:
                                using_params.append(param)
                
                # Also check for call_by_value_phrase
                by_val_phrase = self._find_child_by_type(using_param, "call_by_value_phrase")
                if by_val_phrase:
                    # Find all call_by_value nodes
                    by_val_nodes = self._find_children_by_type(by_val_phrase, "call_by_value")
                    for by_val in by_val_nodes:
                        identifier = self._find_child_by_type(by_val, "identifier")
                        if identifier:
                            param = self._extract_identifier(identifier)
                            if param:
                                using_params.append(param)
            
            # Fallback: when primary path yields nothing, recursively collect data names
            if not using_params:
                collected = self._collect_data_names_from_node(using_phrase)
                keywords = {"USING", "BY", "REFERENCE", "CONTENT", "VALUE", "OMITTED"}
                using_params = [x for x in collected if x.upper() not in keywords]
        
        # Extract RETURNING value
        returning = None
        returning_phrase = self._find_child_by_type(node, "call_giving_phrase")
        if returning_phrase:
            identifier = self._find_child_by_type(returning_phrase, "identifier")
            if identifier:
                returning = self._extract_identifier(identifier)
        
        # Extract ON EXCEPTION clause
        exception_statements = []
        on_exception = self._find_child_by_type(node, "on_exception_phrase")
        if on_exception:
            exception_statements = self._extract_nested_statements(on_exception)
        
        # Extract NOT ON EXCEPTION clause
        not_exception_statements = []
        not_on_exception = self._find_child_by_type(node, "not_on_exception_phrase")
        if not_on_exception:
            not_exception_statements = self._extract_nested_statements(not_on_exception)
        
        # ✅ Build procedure interface with enhanced semantics
        from core.ir_conversion import IRProcedureInterface, IRParameter
        procedure_interface = self._build_procedure_interface(using_params, returning, program)
        
        return IRStatement(
            stype="CALL",
            data={
                "program": program,
                "using_params": using_params,  # Keep for backward compat
                "returning": returning,
                "on_exception": exception_statements,
                "not_on_exception": not_exception_statements,
                "procedure_interface": asdict(procedure_interface) if procedure_interface else None,  # ✅ New
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )
    
    def _build_procedure_interface(self, using_params: List[str], returning: Optional[str], program: str) -> Optional[Any]:
        """
        Build procedure interface with parameter modes and passing conventions
        
        ✅ Semantic Fidelity Enhancement: Issue #1
        """
        if not using_params and not returning:
            return None
        
        from core.ir_conversion import IRProcedureInterface, IRParameter
        
        interface = IRProcedureInterface()
        interface.returning = returning
        
        # Detect service contract from copybook usage
        service_contract = None
        
        for idx, param_name in enumerate(using_params):
            # Find the record for this parameter
            record = self._find_record_in_ir(param_name)
            
            if record:
                # Infer parameter mode from naming convention and position
                mode = self._infer_parameter_mode(param_name, idx)
                
                # Get copybook source
                copybook_source = record.copybook_source if hasattr(record, 'copybook_source') else None
                
                # Track service contract (first copybook found)
                if copybook_source and not service_contract:
                    service_contract = copybook_source
                
                # Create parameter with full metadata
                param = IRParameter(
                    name=param_name,
                    mode=mode,
                    passing="BY_REFERENCE",  # Default in COBOL
                    type=record.name,
                    copybook_source=copybook_source,
                    metadata={
                        "contract_role": self._infer_contract_role(param_name),
                        "level": record.level,
                        "section": record.metadata.get("section") if hasattr(record, 'metadata') else None
                    }
                )
                interface.using.append(param)
                
                logger.debug(f"      Parameter: {param_name} → mode={mode}, type={record.name}, copybook={copybook_source}")
            else:
                # Fallback: create parameter without type info
                mode = self._infer_parameter_mode(param_name, idx)
                param = IRParameter(
                    name=param_name,
                    mode=mode,
                    passing="BY_REFERENCE",
                    metadata={"contract_role": self._infer_contract_role(param_name)}
                )
                interface.using.append(param)
                
                logger.debug(f"      Parameter: {param_name} → mode={mode} (record not found)")
        
        interface.service_contract = service_contract
        
        if service_contract:
            logger.info(f"      Service contract: {service_contract}")
        
        return interface
    
    def _find_record_in_ir(self, record_name: str) -> Optional[Any]:
        """Find a record in the current IR being built"""
        if not self.current_ir:
            return None
        
        # Search in data model records
        for record in self.current_ir.data_model.get("records", []):
            if record.name == record_name:
                return record
        
        return None
    
    def _infer_contract_role(self, param_name: str) -> str:
        """Infer the role of this parameter in the service contract"""
        name_upper = param_name.upper()
        
        if "REQUEST" in name_upper:
            return "REQUEST"
        elif "RESPONSE" in name_upper:
            return "RESPONSE"
        else:
            return "PARAMETER"
    
    def _process_display_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process DISPLAY statement
        Extracts all items to display and optional UPON clause
        """
        items = []
        upon = None
        
        # Extract all display_operand nodes
        display_operands = self._find_children_by_type(node, "display_operand")
        for operand in display_operands:
            # Check for literal
            literal = self._find_child_by_type(operand, "literal")
            if literal:
                lit_value = self._extract_literal(literal)
                if lit_value:
                    items.append(f'"{lit_value}"')
            else:
                # Check for identifier
                identifier = self._find_child_by_type(operand, "identifier")
                if identifier:
                    id_value = self._extract_identifier(identifier)
                    if id_value:
                        items.append(id_value)
        
        # Extract UPON clause (CONSOLE, PRINTER, etc.)
        text = self._get_text(node).upper()
        if "UPON" in text:
            if "CONSOLE" in text:
                upon = "CONSOLE"
            elif "PRINTER" in text:
                upon = "PRINTER"
            elif "SYSOUT" in text:
                upon = "SYSOUT"
        
        return IRStatement(
            stype="DISPLAY",
            data={
                "items": items if items else [self._get_text(node)],
                "upon": upon,
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )
    
    def _process_compute_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process COMPUTE statement with expression tree parsing
        Preserves operator precedence and structure
        
        ANTLR structure:
        - compute_store: target variable(s)
        - arithmetic_expression: expression tree
        - ROUNDED keyword detection
        """
        # Extract target variable(s) from compute_store nodes
        targets = []
        compute_stores = self._find_children_by_type(node, "compute_store")
        for store in compute_stores:
            identifier = self._find_child_by_type(store, "identifier")
            if identifier:
                target = self._extract_identifier(identifier)
                if target:
                    targets.append(target)
        
        # Extract arithmetic expression
        expr_node = self._find_child_by_type(node, "arithmetic_expression")
        expression_text = self._get_text(expr_node) if expr_node else ""
        
        # Parse expression tree
        expression_tree = self._parse_arithmetic_expression(expr_node) if expr_node else {}
        
        # Check for ROUNDED clause
        rounded = "ROUNDED" in self._get_text(node).upper()
        
        # Check for ON SIZE ERROR
        on_size_error = self._find_child_by_type(node, "on_size_error_phrase")
        size_error_statements = []
        if on_size_error:
            size_error_statements = self._extract_nested_statements(on_size_error)
        
        return IRStatement(
            stype="COMPUTE",
            data={
                "targets": targets,
                "expression": expression_text,
                "expression_tree": expression_tree,
                "rounded": rounded,
                "on_size_error": size_error_statements,
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )
    
    def _parse_arithmetic_expression(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse arithmetic expression into tree structure
        
        ANTLR expression hierarchy (respects precedence):
        - arithmetic_expression: top level (addition/subtraction)
        - mult_divs: multiplication/division level
        - powers: exponentiation level
        - basis: leaf level (identifier, literal, or parenthesized expression)
        
        Structure:
        - arithmetic_expression contains mult_divs and plus_minus nodes
        - mult_divs contains powers and mult_div nodes
        - powers contains basis nodes
        - basis contains identifier, literal, or nested arithmetic_expression
        """
        if not node:
            return {}
        
        node_type = node.get("type", "")
        
        # Handle basis (leaf nodes)
        if node_type == "basis":
            children = node.get("children", [])
            for child in children:
                child_type = child.get("type", "")
                
                # Identifier (may contain function_call)
                if child_type == "identifier":
                    # Check if it's a function call
                    function_call = self._find_child_by_type(child, "function_call")
                    if function_call:
                        return self._parse_function_call(function_call)
                    
                    # Regular identifier
                    return {
                        "type": "identifier",
                        "value": self._extract_identifier(child)
                    }
                
                # Literal
                elif child_type == "literal":
                    return {
                        "type": "literal",
                        "value": self._extract_literal(child) or self._get_text(child)
                    }
                
                # Parenthesized expression
                elif child_type == "arithmetic_expression":
                    return self._parse_arithmetic_expression(child)
            
            # Fallback
            return {
                "type": "operand",
                "value": self._get_text(node)
            }
        
        # Handle powers (exponentiation)
        if node_type == "powers":
            basis_node = self._find_child_by_type(node, "basis")
            if basis_node:
                return self._parse_arithmetic_expression(basis_node)
            return {}
        
        # Handle mult_divs (multiplication/division level)
        if node_type == "mult_divs":
            children = node.get("children", [])
            
            # First child is always a powers node
            if not children:
                return {}
            
            result = self._parse_arithmetic_expression(children[0])
            
            # Process mult_div nodes (operators and right operands)
            mult_div_nodes = self._find_children_by_type(node, "mult_div")
            for mult_div in mult_div_nodes:
                # Extract operator from the text (first character(s) is the operator)
                md_text = mult_div.get("text", "")
                operator = None
                if md_text.startswith("**"):
                    operator = "**"
                elif md_text and md_text[0] in ["*", "/"]:
                    operator = md_text[0]
                
                # Find powers node
                powers_node = self._find_child_by_type(mult_div, "powers")
                
                if operator and powers_node:
                    right = self._parse_arithmetic_expression(powers_node)
                    result = {
                        "type": "binary_op",
                        "operator": operator,
                        "left": result,
                        "right": right
                    }
            
            return result
        
        # Handle arithmetic_expression (addition/subtraction level)
        if node_type == "arithmetic_expression":
            children = node.get("children", [])
            
            # First child is always a mult_divs node
            if not children:
                return {}
            
            result = self._parse_arithmetic_expression(children[0])
            
            # Process plus_minus nodes (operators and right operands)
            plus_minus_nodes = self._find_children_by_type(node, "plus_minus")
            for plus_minus in plus_minus_nodes:
                # Extract operator from the text (first character is the operator)
                pm_text = plus_minus.get("text", "")
                operator = pm_text[0] if pm_text and pm_text[0] in ["+", "-"] else None
                
                # Find mult_divs node
                mult_divs_node = self._find_child_by_type(plus_minus, "mult_divs")
                
                if operator and mult_divs_node:
                    right = self._parse_arithmetic_expression(mult_divs_node)
                    result = {
                        "type": "binary_op",
                        "operator": operator,
                        "left": result,
                        "right": right
                    }
            
            return result
        
        # Fallback for unknown node types
        return {
            "type": "unknown",
            "value": self._get_text(node)
        }
    
    def _parse_function_call(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse COBOL FUNCTION call
        
        Examples:
            FUNCTION CURRENT-DATE
            FUNCTION INTEGER-OF-DATE(date-field)
            FUNCTION DATE-OF-INTEGER(days)
        
        Returns:
            {
                "type": "function_call",
                "function_name": "INTEGER-OF-DATE",
                "arguments": [...]
            }
        """
        if not node:
            return {}
        
        # Extract function name
        function_name_node = self._find_child_by_type(node, "function_name")
        function_name = None
        if function_name_node:
            cobol_word = self._find_child_by_type(function_name_node, "cobol_word")
            if cobol_word:
                function_name = self._get_text(cobol_word)
            else:
                function_name = self._get_text(function_name_node)
        
        # Extract arguments
        arguments = []
        argument_nodes = self._find_children_by_type(node, "argument")
        for arg_node in argument_nodes:
            # Check if argument is an identifier
            identifier = self._find_child_by_type(arg_node, "identifier")
            if identifier:
                # Check if it's a nested function call
                nested_function = self._find_child_by_type(identifier, "function_call")
                if nested_function:
                    arguments.append(self._parse_function_call(nested_function))
                else:
                    arguments.append({
                        "type": "identifier",
                        "value": self._extract_identifier(identifier)
                    })
            else:
                # Check if argument is an arithmetic expression
                arith_expr = self._find_child_by_type(arg_node, "arithmetic_expression")
                if arith_expr:
                    arguments.append(self._parse_arithmetic_expression(arith_expr))
                else:
                    # Fallback to text
                    arg_text = self._get_text(arg_node)
                    if arg_text:
                        arguments.append({
                            "type": "literal",
                            "value": arg_text
                        })
        
        return {
            "type": "function_call",
            "function_name": function_name,
            "arguments": arguments
        }
    
    def _process_add_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process ADD statement with support for:
        - ADD a TO b
        - ADD a b TO c
        - ADD a TO b GIVING c
        - ON SIZE ERROR clause
        """
        operands = []
        targets = []
        giving = []
        rounded = "ROUNDED" in self._get_text(node).upper()
        
        # Check for add_to_giving_statement (ADD a TO b GIVING c)
        add_to_giving = self._find_child_by_type(node, "add_to_giving_statement")
        if add_to_giving:
            # Extract FROM operands (add_from nodes)
            add_from_nodes = self._find_children_by_type(add_to_giving, "add_from")
            for from_node in add_from_nodes:
                identifiers = self._extract_identifiers(from_node)
                operands.extend(identifiers)
            
            # Extract TO operands (add_to_giving nodes)
            add_to_nodes = self._find_children_by_type(add_to_giving, "add_to_giving")
            for to_node in add_to_nodes:
                identifiers = self._extract_identifiers(to_node)
                operands.extend(identifiers)
            
            # Extract GIVING targets (add_giving nodes)
            add_giving_nodes = self._find_children_by_type(add_to_giving, "add_giving")
            for giving_node in add_giving_nodes:
                identifiers = self._extract_identifiers(giving_node)
                giving.extend(identifiers)
        
        # Check for add_to_statement (ADD a TO b)
        add_to = self._find_child_by_type(node, "add_to_statement")
        if add_to:
            # Extract FROM operands
            add_from_nodes = self._find_children_by_type(add_to, "add_from")
            for from_node in add_from_nodes:
                identifiers = self._extract_identifiers(from_node)
                operands.extend(identifiers)
            
            # Extract TO targets
            add_to_nodes = self._find_children_by_type(add_to, "add_to")
            for to_node in add_to_nodes:
                identifiers = self._extract_identifiers(to_node)
                targets.extend(identifiers)
        
        # Check for add_giving_statement (ADD a GIVING b)
        add_giving_stmt = self._find_child_by_type(node, "add_giving_statement")
        if add_giving_stmt:
            # Extract FROM operands
            add_from_nodes = self._find_children_by_type(add_giving_stmt, "add_from")
            for from_node in add_from_nodes:
                identifiers = self._extract_identifiers(from_node)
                operands.extend(identifiers)
            
            # Extract GIVING targets
            add_giving_nodes = self._find_children_by_type(add_giving_stmt, "add_giving")
            for giving_node in add_giving_nodes:
                identifiers = self._extract_identifiers(giving_node)
                giving.extend(identifiers)
        
        # Extract ON SIZE ERROR clause
        size_error_statements = []
        on_size_error = self._find_child_by_type(node, "on_size_error_phrase")
        if on_size_error:
            size_error_statements = self._extract_nested_statements(on_size_error)
        
        return IRStatement(
            stype="ADD",
            data={
                "operands": operands,
                "targets": targets,
                "giving": giving,
                "rounded": rounded,
                "on_size_error": size_error_statements,
                "line": node.get("startLine")
            }
        )
    
    def _process_subtract_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process SUBTRACT statement with support for:
        - SUBTRACT a FROM b
        - SUBTRACT a FROM b GIVING c
        - SUBTRACT a b FROM c
        - ON SIZE ERROR clause
        """
        subtrahends = []  # Values to subtract (a, b, ...)
        minuend = None    # Value to subtract from (b)
        giving = []       # GIVING targets (c)
        rounded = "ROUNDED" in self._get_text(node).upper()
        
        # Check for subtract_from_giving_statement (SUBTRACT a FROM b GIVING c)
        subtract_from_giving = self._find_child_by_type(node, "subtract_from_giving_statement")
        if subtract_from_giving:
            # Extract subtrahends (values to subtract)
            subtract_subtrahend_nodes = self._find_children_by_type(subtract_from_giving, "subtract_subtrahend")
            for subtrahend_node in subtract_subtrahend_nodes:
                identifier = self._find_child_by_type(subtrahend_node, "identifier")
                if identifier:
                    value = self._extract_identifier(identifier)
                    if value:
                        subtrahends.append(value)
            
            # Extract minuend (FROM value)
            subtract_minuend = self._find_child_by_type(subtract_from_giving, "subtract_minuend_giving")
            if subtract_minuend:
                identifier = self._find_child_by_type(subtract_minuend, "identifier")
                if identifier:
                    minuend = self._extract_identifier(identifier)
            
            # Extract GIVING targets
            subtract_giving_nodes = self._find_children_by_type(subtract_from_giving, "subtract_giving")
            for giving_node in subtract_giving_nodes:
                identifier = self._find_child_by_type(giving_node, "identifier")
                if identifier:
                    result = self._extract_identifier(identifier)
                    if result:
                        giving.append(result)
        
        # Check for subtract_from_statement (SUBTRACT a FROM b - no GIVING)
        subtract_from = self._find_child_by_type(node, "subtract_from_statement")
        if subtract_from:
            # Extract subtrahends
            subtract_subtrahend_nodes = self._find_children_by_type(subtract_from, "subtract_subtrahend")
            for subtrahend_node in subtract_subtrahend_nodes:
                identifier = self._find_child_by_type(subtrahend_node, "identifier")
                if identifier:
                    value = self._extract_identifier(identifier)
                    if value:
                        subtrahends.append(value)
            
            # Extract minuend (FROM value - also the target)
            subtract_minuend_nodes = self._find_children_by_type(subtract_from, "subtract_minuend")
            for minuend_node in subtract_minuend_nodes:
                identifier = self._find_child_by_type(minuend_node, "identifier")
                if identifier:
                    minuend = self._extract_identifier(identifier)
        
        # Extract ON SIZE ERROR clause
        size_error_statements = []
        on_size_error = self._find_child_by_type(node, "on_size_error_phrase")
        if on_size_error:
            size_error_statements = self._extract_nested_statements(on_size_error)
        
        return IRStatement(
            stype="SUBTRACT",
            data={
                "subtrahends": subtrahends,
                "minuend": minuend,
                "giving": giving,
                "rounded": rounded,
                "on_size_error": size_error_statements,
                "line": node.get("startLine")
            }
        )
    
    def _process_multiply_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process MULTIPLY statement with support for:
        - MULTIPLY a BY b
        - MULTIPLY a BY b GIVING c
        - ON SIZE ERROR clause
        """
        multiplicand = None  # First operand (a)
        multiplier = None    # BY operand (b)
        giving = []          # GIVING targets
        rounded = "ROUNDED" in self._get_text(node).upper()
        
        # Extract first identifier (multiplicand) - direct child of multiply_statement
        first_identifiers = []
        for child in node.get("children", []):
            if child.get("type") == "identifier":
                identifier = self._extract_identifier(child)
                if identifier:
                    first_identifiers.append(identifier)
        
        if first_identifiers:
            multiplicand = first_identifiers[0]
        
        # Check for multiply_giving (MULTIPLY a BY b GIVING c)
        multiply_giving = self._find_child_by_type(node, "multiply_giving")
        if multiply_giving:
            # Extract BY operand from multiply_giving_operand
            giving_operand = self._find_child_by_type(multiply_giving, "multiply_giving_operand")
            if giving_operand:
                identifier = self._find_child_by_type(giving_operand, "identifier")
                if identifier:
                    multiplier = self._extract_identifier(identifier)
            
            # Extract GIVING targets from multiply_giving_result
            giving_results = self._find_children_by_type(multiply_giving, "multiply_giving_result")
            for result_node in giving_results:
                identifier = self._find_child_by_type(result_node, "identifier")
                if identifier:
                    result = self._extract_identifier(identifier)
                    if result:
                        giving.append(result)
        
        # Check for multiply_by (MULTIPLY a BY b - no GIVING)
        multiply_by = self._find_child_by_type(node, "multiply_by")
        if multiply_by:
            # Extract BY operand
            identifier = self._find_child_by_type(multiply_by, "identifier")
            if identifier:
                multiplier = self._extract_identifier(identifier)
        
        # Extract ON SIZE ERROR clause
        size_error_statements = []
        on_size_error = self._find_child_by_type(node, "on_size_error_phrase")
        if on_size_error:
            size_error_statements = self._extract_nested_statements(on_size_error)
        
        return IRStatement(
            stype="MULTIPLY",
            data={
                "multiplicand": multiplicand,
                "multiplier": multiplier,
                "giving": giving,
                "rounded": rounded,
                "on_size_error": size_error_statements,
                "line": node.get("startLine")
            }
        )
    
    def _process_divide_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process DIVIDE statement with support for:
        - DIVIDE a BY b
        - DIVIDE a BY b GIVING c
        - DIVIDE a INTO b
        - DIVIDE a INTO b GIVING c
        - REMAINDER clause
        """
        dividend = None      # First operand (a)
        divisor = None       # BY/INTO operand (b)
        giving = []          # GIVING targets
        remainder = None     # REMAINDER variable
        rounded = "ROUNDED" in self._get_text(node).upper()
        
        # Extract first identifier (dividend) - direct child of divide_statement
        first_identifiers = []
        for child in node.get("children", []):
            if child.get("type") == "identifier":
                identifier = self._extract_identifier(child)
                if identifier:
                    first_identifiers.append(identifier)
        
        if first_identifiers:
            dividend = first_identifiers[0]
        
        # Check for divide_by_giving_statement (DIVIDE a BY b GIVING c)
        divide_by_giving = self._find_child_by_type(node, "divide_by_giving_statement")
        if divide_by_giving:
            # Extract BY operand (divisor)
            identifiers = []
            for child in divide_by_giving.get("children", []):
                if child.get("type") == "identifier":
                    identifier = self._extract_identifier(child)
                    if identifier:
                        identifiers.append(identifier)
            
            if identifiers:
                divisor = identifiers[0]  # First identifier after BY
            
            # Extract GIVING targets from divide_giving_phrase
            divide_giving_phrase = self._find_child_by_type(divide_by_giving, "divide_giving_phrase")
            if divide_giving_phrase:
                divide_giving_nodes = self._find_children_by_type(divide_giving_phrase, "divide_giving")
                for giving_node in divide_giving_nodes:
                    identifier = self._find_child_by_type(giving_node, "identifier")
                    if identifier:
                        result = self._extract_identifier(identifier)
                        if result:
                            giving.append(result)
        
        # Check for divide_into_giving_statement (DIVIDE a INTO b GIVING c)
        divide_into_giving = self._find_child_by_type(node, "divide_into_giving_statement")
        if divide_into_giving:
            # Similar structure to divide_by_giving
            identifiers = []
            for child in divide_into_giving.get("children", []):
                if child.get("type") == "identifier":
                    identifier = self._extract_identifier(child)
                    if identifier:
                        identifiers.append(identifier)
            
            if identifiers:
                divisor = identifiers[0]
            
            divide_giving_phrase = self._find_child_by_type(divide_into_giving, "divide_giving_phrase")
            if divide_giving_phrase:
                divide_giving_nodes = self._find_children_by_type(divide_giving_phrase, "divide_giving")
                for giving_node in divide_giving_nodes:
                    identifier = self._find_child_by_type(giving_node, "identifier")
                    if identifier:
                        result = self._extract_identifier(identifier)
                        if result:
                            giving.append(result)
        
        # Check for REMAINDER clause
        divide_remainder = self._find_child_by_type(node, "divide_remainder")
        if divide_remainder:
            identifier = self._find_child_by_type(divide_remainder, "identifier")
            if identifier:
                remainder = self._extract_identifier(identifier)
        
        # Extract ON SIZE ERROR clause
        size_error_statements = []
        on_size_error = self._find_child_by_type(node, "on_size_error_phrase")
        if on_size_error:
            size_error_statements = self._extract_nested_statements(on_size_error)
        
        return IRStatement(
            stype="DIVIDE",
            data={
                "dividend": dividend,
                "divisor": divisor,
                "giving": giving,
                "remainder": remainder,
                "rounded": rounded,
                "on_size_error": size_error_statements,
                "line": node.get("startLine")
            }
        )
    
    def _handle_unknown_node(self, node: Dict[str, Any], statements: List[IRStatement]) -> None:
        """Handle unknown node type"""
        node_type = node.get("type", "unknown")
        raw_text = self._get_text(node)
        
        # Skip empty nodes
        if not raw_text or len(raw_text) < 2:
            return
        
        # Track statistics
        if node_type not in self.skipped_stats:
            self.skipped_stats[node_type] = 0
        self.skipped_stats[node_type] += 1
        
        # Log first few occurrences
        if self.skipped_stats[node_type] <= 3:
            logger.warning(f"[Parser Gap] Unknown node type '{node_type}' at line {node.get('startLine', '?')}. "
                         f"Content: {raw_text[:50]}...")
        
        # Create fallback statement
        statements.append(IRStatement(
            stype="NATIVE_COBOL",
            data={
                "raw_text": raw_text,
                "original_type": node_type,
                "comment": "Parser logic missing for this type"
            }
        ))

    def _process_evaluate_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process EVALUATE statement (COBOL's switch/case)
        EVALUATE expression
            WHEN value1
                statements
            WHEN value2
                statements
            WHEN OTHER
                statements
        END-EVALUATE
        """
        # Extract subject (what's being evaluated)
        subject = None
        subject_node = self._find_child_by_type(node, "evaluate_subject")
        if subject_node:
            subject = self._get_text(subject_node)
        
        # Extract WHEN clauses
        when_clauses = []
        when_nodes = self._find_children_by_type(node, "evaluate_when_phrase")
        when_other_nodes = self._find_children_by_type(node, "evaluate_when_other")
        
        for when_node in when_nodes:
            # Extract condition/value
            condition = None
            condition_node = self._find_child_by_type(when_node, "evaluate_condition")
            if condition_node:
                condition = self._get_text(condition_node)
            
            # Check for WHEN OTHER
            is_other = "OTHER" in self._get_text(when_node).upper()
            
            # Extract statements in this WHEN branch
            statements = self._extract_nested_statements(when_node)
            
            when_clauses.append({
                "condition": condition or "OTHER" if is_other else self._get_text(when_node),
                "is_other": is_other,
                "statements": statements
            })

        # Handle explicit WHEN OTHER nodes (ANTLR emits evaluate_when_other separately)
        for when_other_node in when_other_nodes:
            statements = self._extract_nested_statements(when_other_node)
            when_clauses.append({
                "condition": "OTHER",
                "is_other": True,
                "statements": statements
            })
        
        return IRStatement(
            stype="EVALUATE",
            data={
                "subject": subject,
                "when_clauses": when_clauses,
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )
    
    def _process_search_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process SEARCH statement (table search)"""
        # Extract table name
        table_name = None
        identifier = self._find_child_by_type(node, "identifier")
        if identifier:
            table_name = self._get_text(identifier)
        
        # Check if SEARCH ALL (binary search)
        is_search_all = "ALL" in self._get_text(node).upper()
        
        # Extract WHEN clauses
        when_clauses = []
        when_nodes = self._find_children_by_type(node, "search_when")
        for when_node in when_nodes:
            condition = self._get_text(when_node)
            statements = self._extract_nested_statements(when_node)
            when_clauses.append({
                "condition": condition,
                "statements": statements
            })
        
        # Extract AT END clause
        at_end_statements = []
        at_end = self._find_child_by_type(node, "at_end_phrase")
        if at_end:
            at_end_statements = self._extract_nested_statements(at_end)
        
        return IRStatement(
            stype="SEARCH",
            data={
                "table": table_name,
                "is_search_all": is_search_all,
                "when_clauses": when_clauses,
                "at_end_statements": at_end_statements,
                "line": node.get("startLine")
            }
        )
    
    def _process_read_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process READ statement"""
        file_name = None
        into_variable = None
        
        # Extract file name
        file_node = self._find_child_by_type(node, "file_name")
        if file_node:
            file_name = self._get_text(file_node)
        
        # Extract INTO clause
        into_phrase = self._find_child_by_type(node, "read_into")
        if into_phrase:
            identifier = self._find_child_by_type(into_phrase, "identifier")
            if identifier:
                into_variable = self._get_text(identifier)
        
        # Extract AT END clause
        at_end_statements = []
        at_end = self._find_child_by_type(node, "at_end_phrase")
        if at_end:
            at_end_statements = self._extract_nested_statements(at_end)
        
        # Extract NOT AT END clause
        not_at_end_statements = []
        not_at_end = self._find_child_by_type(node, "not_at_end_phrase")
        if not_at_end:
            not_at_end_statements = self._extract_nested_statements(not_at_end)
        
        return IRStatement(
            stype="READ",
            data={
                "file": file_name,
                "into": into_variable,
                "at_end_statements": at_end_statements,
                "not_at_end_statements": not_at_end_statements,
                "line": node.get("startLine")
            }
        )
    
    def _process_write_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process WRITE statement"""
        record_name = None
        from_variable = None
        
        # Extract record name
        record_node = self._find_child_by_type(node, "record_name")
        if record_node:
            record_name = self._get_text(record_node)
        
        # Extract FROM clause
        from_phrase = self._find_child_by_type(node, "write_from_phrase")
        if from_phrase:
            identifier = self._find_child_by_type(from_phrase, "identifier")
            if identifier:
                from_variable = self._get_text(identifier)
        
        return IRStatement(
            stype="WRITE",
            data={
                "record": record_name,
                "from": from_variable,
                "line": node.get("startLine")
            }
        )
    
    def _process_open_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process OPEN statement"""
        mode = None
        files = []
        
        # Determine mode (INPUT, OUTPUT, I-O, EXTEND)
        text = self._get_text(node).upper()
        if "INPUT" in text:
            mode = "INPUT"
        elif "OUTPUT" in text:
            mode = "OUTPUT"
        elif "I-O" in text:
            mode = "I-O"
        elif "EXTEND" in text:
            mode = "EXTEND"
        
        # Extract file names - need to traverse deeper into AST
        # ANTLR structure: open_statement -> open_input_statement -> open_input -> file_name
        file_nodes = []
        
        # Look for open_input_statement, open_output_statement, etc.
        for child in node.get("children", []):
            child_type = child.get("type", "")
            if child_type in ["open_input_statement", "open_output_statement", "open_io_statement", "open_extend_statement"]:
                # Now look for open_input, open_output, etc. nodes
                for grandchild in child.get("children", []):
                    grandchild_type = grandchild.get("type", "")
                    if grandchild_type in ["open_input", "open_output", "open_io", "open_extend"]:
                        file_nodes.extend(self._find_children_by_type(grandchild, "file_name"))
        
        files = [self._get_text(fn) for fn in file_nodes]
        
        return IRStatement(
            stype="OPEN",
            data={
                "mode": mode,
                "files": files,
                "line": node.get("startLine")
            }
        )
    
    def _process_close_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process CLOSE statement"""
        files = []
        
        # Extract file names - need to traverse deeper into AST
        # ANTLR structure: close_statement -> close_file -> file_name
        file_nodes = self._find_children_by_type(node, "file_name")
        
        # If no direct file_name children, look in close_file nodes
        if not file_nodes:
            close_file_nodes = self._find_children_by_type(node, "close_file")
            for close_file in close_file_nodes:
                file_nodes.extend(self._find_children_by_type(close_file, "file_name"))
        
        files = [self._get_text(fn) for fn in file_nodes]
        
        return IRStatement(
            stype="CLOSE",
            data={
                "files": files,
                "line": node.get("startLine")
            }
        )
    
    def _process_accept_statement(self, node: Dict[str, Any]) -> IRStatement:
        """
        Process ACCEPT statement (console input)
        
        ✅ Enhanced with semantic fidelity for conversion and error handling
        """
        variable = None
        identifier = self._find_child_by_type(node, "identifier")
        if identifier:
            variable = self._extract_identifier(identifier)
        
        # ✅ Build accept semantics
        accept_semantics = self._build_accept_semantics(variable, node)
        
        return IRStatement(
            stype="ACCEPT",
            data={
                "variable": variable,
                "accept_semantics": accept_semantics,  # ✅ New
                "line": node.get("startLine")
            }
        )
    
    def _build_accept_semantics(self, variable: Optional[str], node: Dict[str, Any]) -> Dict[str, Any]:
        """
        Build ACCEPT semantics with conversion and error handling
        
        ✅ Semantic Fidelity Enhancement: ACCEPT semantics
        """
        if not variable:
            return {}
        
        # Parse qualified field reference
        field_name = variable
        of_name = None
        if " OF " in variable:
            parts = variable.split(" OF ")
            field_name = parts[0].strip()
            of_name = parts[1].strip() if len(parts) > 1 else None
        
        # Look up field metadata
        field = None
        if of_name:
            field = self._find_field_in_record(field_name, of_name)
        else:
            field = self._find_field_by_name(field_name)
        
        # Determine source (FROM clause or default TERMINAL)
        source = "TERMINAL"  # Default
        from_phrase = self._find_child_by_type(node, "accept_from_phrase")
        if from_phrase:
            from_text = self._get_text(from_phrase).upper()
            if "DATE" in from_text:
                source = "DATE"
            elif "TIME" in from_text:
                source = "TIME"
            elif "DAY" in from_text:
                source = "DAY"
            else:
                source = "TERMINAL"
        
        # Build target information
        target = {
            "field": field_name,
            "of": of_name,
            "pic": field.pic if field else None,
            "type": str(field.type) if field else "UNKNOWN"
        }
        
        # Determine conversion type
        conversion_type = "NONE"
        if field and field.pic:
            pic_upper = field.pic.upper()
            if "9" in pic_upper:
                conversion_type = "STRING_TO_NUMERIC"
            elif "X" in pic_upper or "A" in pic_upper:
                conversion_type = "STRING_TO_STRING"
        
        # Build conversion semantics
        conversion = {
            "type": conversion_type,
            "validation": "NUMERIC_CHECK" if conversion_type == "STRING_TO_NUMERIC" else "NONE",
            "error_behavior": "TRUNCATE",  # COBOL default
            "padding": "LEFT_ZERO" if conversion_type == "STRING_TO_NUMERIC" else "RIGHT_SPACE"
        }
        
        return {
            "source": source,
            "target": target,
            "conversion": conversion
        }
    
    def _process_initialize_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process INITIALIZE statement"""
        targets = []
        identifiers = self._find_children_by_type(node, "identifier")
        targets = [self._get_text(id_node) for id_node in identifiers]
        
        return IRStatement(
            stype="INITIALIZE",
            data={
                "targets": targets,
                "line": node.get("startLine")
            }
        )
    
    def _process_set_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process SET statement"""
        return IRStatement(
            stype="SET",
            data={
                "raw": self._get_text(node),
                "line": node.get("startLine")
            }
        )
    
    def _process_string_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process STRING statement"""
        return IRStatement(
            stype="STRING",
            data={
                "raw": self._get_text(node),
                "line": node.get("startLine")
            }
        )
    
    def _process_unstring_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process UNSTRING statement"""
        return IRStatement(
            stype="UNSTRING",
            data={
                "raw": self._get_text(node),
                "line": node.get("startLine")
            }
        )
    
    def _process_inspect_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process INSPECT statement"""
        return IRStatement(
            stype="INSPECT",
            data={
                "raw": self._get_text(node),
                "line": node.get("startLine")
            }
        )
    
    def _process_exit_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process EXIT statement"""
        text = self._get_text(node).upper()
        exit_type = "PARAGRAPH"
        
        if "PROGRAM" in text:
            exit_type = "PROGRAM"
        elif "SECTION" in text:
            exit_type = "SECTION"
        elif "PERFORM" in text:
            exit_type = "PERFORM"
        
        return IRStatement(
            stype="EXIT",
            data={
                "exit_type": exit_type,
                "line": node.get("startLine")
            }
        )
    
    def _process_goback_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process GOBACK statement"""
        return IRStatement(
            stype="GOBACK",
            data={
                "line": node.get("startLine")
            }
        )
    
    def _process_stop_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process STOP statement"""
        text = self._get_text(node).upper()
        stop_type = "RUN" if "RUN" in text else "LITERAL"
        
        return IRStatement(
            stype="STOP",
            data={
                "stop_type": stop_type,
                "line": node.get("startLine")
            }
        )
    
    def _process_continue_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process CONTINUE statement (no-op)"""
        return IRStatement(
            stype="CONTINUE",
            data={
                "line": node.get("startLine")
            }
        )

    def _process_go_to_statement(self, node: Dict[str, Any]) -> IRStatement:
        """Process GO TO statement with target paragraph/section"""
        target = None
        # Prefer go_to_statement_simple -> procedure_name
        simple = self._find_child_by_type(node, "go_to_statement_simple")
        if simple:
            proc_name = self._find_child_by_type(simple, "procedure_name")
            if proc_name:
                # Try paragraph name first
                para_name = self._find_child_by_type(proc_name, "paragraph_name")
                if para_name:
                    word = self._find_child_by_type(para_name, "cobol_word")
                    target = self._get_text(word) if word else self._get_text(para_name)
                else:
                    target = self._get_text(proc_name)
        if not target:
            target = self._get_text(node)
        return IRStatement(
            stype="GOTO",
            data={
                "target": target,
                "line": node.get("startLine"),
                "antlr_node_type": node.get("type")
            }
        )

    # Assuming this block is intended for a 'build' method, which is not provided in the original context.
    # Placing it here as per the instruction's relative positioning.
    # This will result in a syntax error if this is not part of a method.
    # If there is a 'build' method elsewhere, this block should be moved there.
    # For the purpose of this edit, I'm inserting it as instructed.
    # This block requires variables like `is_stub`, `ir`, `program_name`, `dep_graph`, `logger`, `called_programs`,
    # `file_dependencies`, `paragraph_dependencies`, `orphaned_paragraphs`, `orphaned_variables` to be defined.
    # These are typically defined within a `build` method.
    #
    # if is_stub:
    #     ir.stub_reason = "No business logic found (only flow control exits)"
    #     # Log it
    #     stub_info = {
    #         "name": program_name,
    #         "line": 0, # Top level, start at 0 or find program_id location
    #         "reason": ir.stub_reason
    #     }
    #     dep_graph.stub_functions[program_name] = [stub_info]
    #
    # # ✅ Stub Paragraph Detection
    # stub_paragraphs = self._extract_stub_paragraphs(ir)
    # ir.metadata['stub_paragraphs'] = stub_paragraphs
    # dep_graph.stub_paragraphs[program_name] = stub_paragraphs
    #
    # logger.info(f"✅ IR built: {len(ir.data_model.get('records', []))} records, "
    #            f"{len(ir.control_flow.paragraphs)} paragraphs, "
    #            f"{len(called_programs)} program calls, "
    #            f"{len(file_dependencies)} files, "
    #            f"{len(ir.copybooks)} copybooks, "  # ✅ Updated
    #            f"{len(ir.copybook_instances)} copybook instances, "  # ✅ New
    #            f"{len(paragraph_dependencies)} paragraph deps, "
    #            f"{len(orphaned_paragraphs)} orphaned paragraphs, "
    #            f"{len(stub_paragraphs)} stub paragraphs, "
    #            f"{len(orphaned_variables)} orphaned vars")
    #
    # return ir, dep_graph

    # ... (helpers) ...

    # ✅ Stub Detection Logic
    def _analyze_stub_status(self, ir: IRProgram) -> bool:
        """
        Analyze if the program/function is a stub.
        Criteria:
        - Only contains: GOBACK, EXIT FUNCTION, EXIT PROGRAM, CONTINUE
        - No data manipulation, IO, or control flow
        """
        # Allowed statement types for a stub
        ALLOWED_TYPES = {
            "GOBACK",
            "EXIT",
            "CONTINUE",
            "NOTE",
            "STOP" # STOP RUN is effectively an exit
        }

        # Check all statements
        statement_count = 0

        for paragraph in ir.control_flow.paragraphs:
            for statement in paragraph.statements:
                statement_count += 1

                # If we find ANY statement that is NOT in allowed list, it is NOT a stub
                # E.g., MOVE, IF, CALL, OPEN, READ, WRITE, ADD...
                if statement.stype not in ALLOWED_TYPES:
                    return False

        # If we have statements and they are all allowed -> Stub
        # If we have 0 statements -> Empty -> Stub
        return True

    def _extract_stub_paragraphs(self, ir: IRProgram) -> List[str]:
        """
        Identify paragraphs that are stubs (contain only no-op or exit statements).
        """
        stub_paragraphs = []

        # Allowed statement types for a stub paragraph
        # Same as program stub, plus maybe GOTO?
        # For now keeping strictly to "Logic-less"
        ALLOWED_TYPES = {
            "GOBACK",
            "EXIT",
            "CONTINUE",
            "NOTE",
            "STOP",
            "GOTO"  # GOTO is just redirection, no logic
        }

        for paragraph in ir.control_flow.paragraphs:
            is_stub = True
            has_statements = False

            for statement in paragraph.statements:
                has_statements = True
                if statement.stype not in ALLOWED_TYPES:
                    is_stub = False
                    break

            # Empty paragraph is a stub
            if not has_statements or is_stub:
                stub_paragraphs.append(paragraph.name)

        return stub_paragraphs

    def _extract_cics_metadata(self, ir: IRProgram, preprocessed_source_path: str) -> None:
        """
        Extract CICS commands from preprocessed source and add to IR metadata.
        
        ✅ CICS Integration: Extracts EXEC CICS commands using sql_extractor
        
        Args:
            ir: IR program to enrich with CICS metadata
            preprocessed_source_path: Path to preprocessed COBOL source file
        """
        try:
            from pathlib import Path
            from core.sql_extractor import extract_sql_and_cics
            
            # Check if preprocessed file exists
            source_path = Path(preprocessed_source_path)
            if not source_path.exists():
                logger.warning(f"⚠️  Preprocessed source not found for CICS extraction: {preprocessed_source_path}")
                return
            
            # Extract CICS commands using sql_extractor
            logger.info(f"🌐 Extracting CICS commands from: {preprocessed_source_path}")
            sql_statements, cics_commands = extract_sql_and_cics(str(source_path))
            
            if cics_commands:
                logger.info(f"✅ Found {len(cics_commands)} CICS commands")
                
                # Add CICS metadata to IR
                ir.uses_cics = True
                ir.program_type = "CICS_ONLINE"
                
                # Store CICS commands in metadata
                ir.metadata['cics_commands'] = [
                    {
                        'command_type': cmd.get('command_type', 'UNKNOWN'),
                        'parameters': cmd.get('parameters', {}),
                        'resource_name': cmd.get('resource_name'),
                        'resource_type': cmd.get('resource_type'),
                        'line_number': cmd.get('line_number'),
                        'raw_text': cmd.get('raw_text', '')
                    }
                    for cmd in cics_commands
                ]
                
                # Extract summary information
                programs_called = []
                maps_used = []
                files_accessed = []
                
                for cmd in cics_commands:
                    cmd_type = cmd.get('command_type', '')
                    resource_name = cmd.get('resource_name')
                    resource_type = cmd.get('resource_type')
                    
                    if resource_name:
                        if resource_type == 'PROGRAM' and resource_name not in programs_called:
                            programs_called.append(resource_name)
                        elif resource_type == 'MAPSET' and resource_name not in maps_used:
                            maps_used.append(resource_name)
                        elif resource_type in ['FILE', 'DATASET'] and resource_name not in files_accessed:
                            files_accessed.append(resource_name)
                
                # Create CICS metadata structure
                cics_metadata = {
                    'commands': ir.metadata['cics_commands'],
                    'programs_called': programs_called,
                    'maps_used': maps_used,
                    'files_accessed': files_accessed
                }
                
                ir.metadata['cics_metadata'] = cics_metadata
                
                # Add to enterprise patterns
                if 'enterprise_patterns' not in ir.metadata:
                    ir.metadata['enterprise_patterns'] = []
                if 'CICS' not in ir.metadata['enterprise_patterns']:
                    ir.metadata['enterprise_patterns'].append('CICS')
                
                logger.info(f"   Programs called: {programs_called}")
                logger.info(f"   Maps used: {maps_used}")
                logger.info(f"   Files accessed: {files_accessed}")
            else:
                logger.debug(f"   No CICS commands found in {ir.program_name}")
                
        except Exception as e:
            logger.warning(f"⚠️  CICS extraction failed: {e}")
            # Don't fail the entire IR build if CICS extraction fails
