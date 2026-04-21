"""
Parser Service for Analysis Module

Wraps the parser factory system to support both ANTLR and tree-sitter parsers.
"""
import sys
from pathlib import Path
from typing import Dict, Any, Optional

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from parsers import ParserFactory
from config.config_loader import ConfigLoader
from utils.system_logging import SystemLogger
import json

logger = SystemLogger("modules.analysis.services.parser_service")


class ParserService:
    """Parser service for Analysis Module - supports both ANTLR and tree-sitter"""
    
    def __init__(self, parser_id: Optional[str] = "antlr_proleap"):
        """
        Initialize parser service
        
        Args:
            parser_id: Optional parser ID ('antlr_proleap' or 'tree_sitter')
                      If None, uses the active parser from config/environment
        """
        self.logger = logger
        
        # Load config using ConfigLoader (which loads .env file)
        config_loader = ConfigLoader()
        config = config_loader.load_config()
        
        ParserFactory.initialize(config)
        
        # Get parser (will use environment variable CONVERSION_PARSER_ACTIVE or config default)
        # IMPORTANT: Pass None to get_parser() to use environment variable
        self.parser = ParserFactory.get_parser(parser_id)
        self.parser_id = parser_id or ParserFactory.get_active_parser_id()
        
        logger.info(f"✅ ParserService initialized with parser: {self.parser_id}")
    
    def _remove_location_recursively(self, obj):
        """Recursively remove location and redundant keys from AST"""
        if isinstance(obj, dict):
            cleaned = {}
            skip_keys = [
                'location', 'comment',
                'compilationUnit',
                'line', 'column',
                'symbol', 'symbolName',
            ]
            for key, value in obj.items():
                if key not in skip_keys:
                    cleaned[key] = self._remove_location_recursively(value)
            return cleaned
        elif isinstance(obj, list):
            return [self._remove_location_recursively(item) for item in obj]
        else:
            return obj
    
    def _simplify_ast_for_llm(self, ast_node, max_depth=6, current_depth=0, parent_type=None):
        """
        Simplify AST with SMART depth limiting that preserves control flow.
        
        Enhancements:
        - Skip noise node types (punctuation, low-level tokens)
        - Context-aware depth limiting (preserve control flow, limit data structures)
        - Safe deduplication (only for noise nodes, not control flow)
        - Merge text for certain node types (PICTURE clauses)
        """
        # Node types that should NEVER be truncated (control flow)
        preserve_types = {
            "ifStatement", "evaluateStatement", "whenClause", "when",
            "performStatement", "callStatement", "goToStatement",
            "paragraphDefinition", "sectionDefinition", "paragraph", "section",
            "moveStatement", "computeStatement", "displayStatement",
            "acceptStatement", "addStatement", "subtractStatement",
            "multiplyStatement", "divideStatement", "setStatement",
            "procedureDivision", "procedureDivisionBody"
        }
        
        # Node types that can be depth-limited (data structures)
        limit_depth_types = {
            "dataDescriptionEntry", "dataDescription",
            "fileDescription", "recordDescription",
            "workingStorageSection", "fileSection",
            "dataDivision", "dataDivisionBody"
        }
        
        # Node types to completely skip (noise/punctuation)
        # NOTE: We keep word, integer, string, cobolWord as they contain semantic info
        # (identifiers and literals) needed for IR conversion and code generation
        skip_types = {
            # Punctuation
            ".", ",", ";", "(", ")", "[", "]", "{", "}", 
            # Operators  
            "=", "+", "-", "*", "/", "<", ">", "<=", ">=",
            # Metadata (no semantic value)
            "levelNumber", "rounded", "true", "false",
            # Picture components (merged into parent via merge_text_types)
            "picture_9", "picture_edit", "picture_x"
            # REMOVED: word, integer, string, cobolWord (needed for identifiers/literals)
        }
        
        # Node types safe to deduplicate (won't lose semantic info)
        safe_dedupe_types = {
            "terminal", ".", ",", ";", "levelNumber",
            "comment", "whitespace"
        }
        
        # Node types where we merge child text instead of keeping structure
        merge_text_types = {
            "dataPictureClause", "dataValueClause", 
            "pictureClause", "valueClause"
        }
        
        # Determine effective max depth based on node type
        if isinstance(ast_node, dict):
            node_type = ast_node.get("type", "")
            
            # Control flow: use high depth limit (20, effectively unlimited)
            if node_type in preserve_types:
                effective_max_depth = 20
            # Data structures: use configured depth limit
            elif node_type in limit_depth_types:
                effective_max_depth = max_depth
            # Default: preserve (use high limit)
            else:
                effective_max_depth = 20
        else:
            effective_max_depth = max_depth
        
        if current_depth >= effective_max_depth:
            if isinstance(ast_node, dict):
                return {"type": ast_node.get("type", "unknown"), "...": f"truncated at depth {current_depth}"}
            return "..."
        
        if isinstance(ast_node, dict):
            node_type = ast_node.get("type", "")
            
            # Skip noise node types completely
            if node_type in skip_types:
                return None
            
            # Skip terminal nodes entirely (truncate text)
            if node_type == "terminal":
                return {
                    "type": "terminal",
                    "text": ast_node.get("text", "")[:50]
                }
            
            # For non-terminal nodes, keep type and children
            simplified = {
                "type": node_type
            }
            
            # Process children
            children = ast_node.get("children", [])
            
            # Text merging for certain node types
            if node_type in merge_text_types and children:
                # Merge child text instead of keeping structure
                merged_text_parts = []
                for child in children:
                    if isinstance(child, dict):
                        if "text" in child:
                            merged_text_parts.append(child["text"])
                        elif child.get("type") in skip_types:
                            continue  # Skip noise in text merging
                
                if merged_text_parts:
                    simplified["text"] = " ".join(merged_text_parts)
                    # Don't add children for merged types
                    return simplified
            
            # Process children with SAFE deduplication
            if children:
                simplified_children = []
                seen_hashes = set()  # For safe deduplication
                
                for child in children:
                    simplified_child = self._simplify_ast_for_llm(
                        child, max_depth, current_depth + 1, parent_type=node_type
                    )
                    
                    if simplified_child is None:
                        continue
                    
                    # SAFE deduplication: only for noise nodes, NOT control flow
                    child_type = simplified_child.get("type", "") if isinstance(simplified_child, dict) else ""
                    if child_type in safe_dedupe_types:
                        # Use type+text tuple instead of json.dumps for faster hashing
                        child_text = simplified_child.get("text", "") if isinstance(simplified_child, dict) else ""
                        child_hash = (child_type, child_text)
                        if child_hash in seen_hashes:
                            continue  # Skip duplicate noise node
                        seen_hashes.add(child_hash)
                    
                    simplified_children.append(simplified_child)
                
                if simplified_children:
                    simplified["children"] = simplified_children
            
            # Keep only essential non-child fields
            essential_fields = ["name", "value", "programName", "dataName"]
            for field in essential_fields:
                if field in ast_node:
                    simplified[field] = ast_node[field]
            
            return simplified
            
        elif isinstance(ast_node, list):
            simplified_list = []
            
            for item in ast_node:
                simplified_item = self._simplify_ast_for_llm(item, max_depth, current_depth, parent_type)
                if simplified_item:
                    simplified_list.append(simplified_item)
            
            return simplified_list if simplified_list else None
        else:
            return ast_node
    
    def parse_cobol_code(
        self,
        cobol_code: str,
        file_name: str,
        output_path: Optional[Path] = None,
        conversion_id: Optional[str] = None,
        source_format: str = "VARIABLE",
        source_file_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL code to AST.
        
        Args:
            cobol_code: COBOL source code
            file_name: Name of the COBOL file
            output_path: Path to save AST JSON
            conversion_id: Conversion ID for metadata
            source_format: COBOL source format (VARIABLE, FIXED)
            source_file_path: Optional path to original source file (for copybook resolution)
            
        Returns:
            {
                'success': bool,
                'ast': Dict[str, Any],
                'ast_path': str,
                'error': Optional[str],
                'metadata': Dict[str, Any]
            }
        """
        try:
            # If source_file_path is provided and file exists, use parse_cobol_file
            # This preserves directory context for copybook resolution
            if source_file_path and Path(source_file_path).exists():
                self.logger.info(f"Using source file path for copybook resolution: {source_file_path}")
                result = self.parser.parse_cobol_file(
                    cobol_file_path=source_file_path,
                    source_format=source_format,
                    output_path=output_path  # Pass output_path for preprocessed file saving
                )
            else:
                # Fallback to parse_cobol_code (creates temp file, may lose copybook context)
                result = self.parser.parse_cobol_code(
                    cobol_code=cobol_code,
                    file_name=file_name,
                    source_format=source_format,
                    output_path=output_path  # Pass output_path for preprocessed file saving
                )
            
            # Extract error from metadata if parsing failed
            if not result.get('success'):
                metadata = result.get('metadata', {})
                error_msg = metadata.get('error', 'Unknown parsing error')
                error_details = metadata.get('error_details', error_msg)
                errors_list = metadata.get('errors', [])
                
                self.logger.error(f"Parsing failed: {error_msg}")
                
                # Log detailed errors if available (from ANTLR parser)
                if errors_list:
                    self.logger.error(f"Parser reported {len(errors_list)} errors:")
                    for i, err in enumerate(errors_list[:5], 1):
                        if isinstance(err, dict):
                            line = err.get('line', '?')
                            col = err.get('column', '?')
                            msg = err.get('message', 'Unknown error')
                            self.logger.error(f"  {i}. Line {line}:{col} - {msg}")
                        else:
                            self.logger.error(f"  {i}. {err}")
                    
                    # Create detailed error message
                    first_errors = []
                    for err in errors_list[:3]:
                        if isinstance(err, dict):
                            first_errors.append(f"Line {err.get('line')}:{err.get('column')} - {err.get('message')}")
                        else:
                            first_errors.append(str(err))
                    error_details = "; ".join(first_errors)
                    error_msg = f"{error_msg}: {error_details}"
                
                if error_details and error_details != error_msg:
                    self.logger.error(f"Error details: {error_details}")
                
                result['error'] = error_msg  # Add top-level error key for consistency
                result['error_details'] = error_details  # Add detailed error
            
            # Save to output path if provided
            if output_path and result.get('success'):
                output_path.parent.mkdir(parents=True, exist_ok=True)
                
                # Add conversion_id to metadata if provided
                ast_data = result.get('ast', {})
                if isinstance(ast_data, dict) and conversion_id:
                    if 'metadata' not in ast_data:
                        ast_data['metadata'] = {}
                    ast_data['metadata']['conversion_id'] = conversion_id
                    ast_data['metadata']['stage'] = 1
                
                # EXPLICIT ROUTING: Save AST with metadata for transparent routing
                # Format: {'ast': {...}, 'metadata': {'parser_type': 'antlr', ...}}
                ast_with_metadata = {
                    'ast': ast_data,
                    'metadata': result.get('metadata', {})
                }
                
                # Add conversion_id to metadata if provided
                if conversion_id:
                    ast_with_metadata['metadata']['conversion_id'] = conversion_id
                    ast_with_metadata['metadata']['stage'] = 1
                
                # Save the AST with metadata for explicit routing
                # Use compact JSON (no indent) for large ASTs to reduce I/O time.
                # A 44KB COBOL file can produce a multi-MB AST JSON; indent=2
                # roughly doubles the file size and write time.
                with open(output_path, 'w', encoding='utf-8') as f:
                    json.dump(ast_with_metadata, f, ensure_ascii=False)
                
                result['ast_path'] = str(output_path)
                
                # Log routing information
                parser_type = ast_with_metadata['metadata'].get('parser_type', 'unknown')
                ir_builder = ast_with_metadata['metadata'].get('ir_builder_type', 'unknown')
                self.logger.info(f"✅ AST saved with explicit routing metadata: parser_type={parser_type}, ir_builder={ir_builder}")
                
                return result
            
            return result
            
        except Exception as e:
            self.logger.error(f"Parser service error: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e),
                'ast': None,
                'ast_path': None
            }

