"""
COBOL to Java Conversion Service
Similar to conversion_service.py for SAS to PySpark
"""
import time
import logging
import json
import tiktoken
from typing import Dict, Any, List, Optional, Tuple
from pathlib import Path
from datetime import datetime

# Import COBOL services (relative imports within module)
from .cobol_parser_service import CobolParserService, parse_cobol_file
from .cobol_script_analysis_service import CobolScriptAnalysisService, analyze_cobol_script_level
from .cobol_block_analysis_service import CobolBlockAnalysisService, generate_cobol_conversion_level_summaries

# Import helpers (relative imports within module)
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from helpers.extract_top_level_blocks_cobol import extract_top_level_blocks_cobol
from helpers.node_to_context_cobol import build_context_from_cobol_ast
from helpers.extract_global_context_cobol import extract_global_context_cobol, format_global_context_for_llm

# Import utilities (local copies)
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from llm_config import get_llm
from utils.prompt_library import PromptLibrary
from utils.java_chunker import chunk_java_code, create_java_package_structure
from config.config_loader import get_config
from utils.system_logging import log_system_event

from core.ast_to_gat import process_ast_to_gat
from core.ir_conversion import build_ir_from_ast
from core.cobol_program_summarizer import summarize_cobol_program
from core.java_design_agent import design_java_blueprint

# Import Variable Registry integration
from core.variable_registry_integration import (
    VariableRegistryIntegratedConverter, 
    create_ai_constraint_prompt,
    validate_ai_generated_code
)
from core.variable_registry import build_variable_registry
from utils.system_logging import SystemLogger

# Import enhanced analytics integration
try:
    from core.analytics.analytics_integration import get_analytics_service, AnalyticsIntegrationService
    from core.analytics.models import AnalyticsResults
    from core.analytics.config import AnalyticsDepth, get_config as get_analytics_config, set_analytics_depth
    ANALYTICS_AVAILABLE = True
except ImportError:
    ANALYTICS_AVAILABLE = False
    get_analytics_service = None
    AnalyticsIntegrationService = None
    AnalyticsResults = None
    AnalyticsDepth = None
    get_analytics_config = None
    get_config = None
    set_analytics_depth = None

# Import modular architecture (optional - can be disabled for backward compatibility)
try:
    from modules.analysis import AnalysisModule
    # GenerationModule removed - analysis engine only
    GenerationModule = None
    MODULAR_ARCHITECTURE_AVAILABLE = True
except ImportError:
    MODULAR_ARCHITECTURE_AVAILABLE = False
    AnalysisModule = None
    GenerationModule = None


class CobolConversionService:
    """COBOL to Java conversion service"""

    def __init__(self, output_dir: str = None, use_modular_architecture: bool = True, use_variable_registry: bool = True, analytics_depth: str = "basic"):
        """Initialize conversion service
        
        Args:
            output_dir: Output directory for conversion results
            use_modular_architecture: If True, use modular architecture (AnalysisModule, GenerationModule)
                                     If False, use legacy direct service calls
            use_variable_registry: If True, use Variable Registry for correct method signatures (recommended)
            analytics_depth: Analytics depth level - "minimal", "basic" (default), "full", or "off"
        """
        self.logger = SystemLogger("services.cobol_conversion_service")
        
        if output_dir is None:
            output_dir = get_config('paths.base.output', 'conversion_output')
            if not Path(output_dir).is_absolute():
                project_root = Path(__file__).parent.parent
                output_dir = project_root / output_dir
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Initialize services
        self.parser_service = CobolParserService()
        self.script_analysis_service = CobolScriptAnalysisService()
        self.block_analysis_service = CobolBlockAnalysisService()
        
        # Initialize Variable Registry integration
        self.use_variable_registry = use_variable_registry
        if self.use_variable_registry:
            self.variable_registry_converter = VariableRegistryIntegratedConverter()
            self.logger.info("✅ Variable Registry integration enabled - improved method signatures")
        else:
            self.variable_registry_converter = None
            self.logger.info("⚠️ Variable Registry disabled - may have compilation issues with method signatures")
        
        # Initialize Enhanced Analytics integration with tiered approach
        self.analytics_depth = analytics_depth
        self.analytics_enabled = False
        self.analytics_service = None
        
        if ANALYTICS_AVAILABLE:
            try:
                # Map string depth to enum
                depth_map = {
                    "minimal": AnalyticsDepth.MINIMAL,
                    "basic": AnalyticsDepth.BASIC,
                    "full": AnalyticsDepth.FULL,
                    "off": AnalyticsDepth.OFF
                }
                depth_enum = depth_map.get(analytics_depth.lower(), AnalyticsDepth.BASIC)
                
                # Set global analytics depth
                if set_analytics_depth:
                    set_analytics_depth(depth_enum)
                
                # Initialize analytics service
                self.analytics_service = get_analytics_service()
                self.analytics_enabled = (depth_enum != AnalyticsDepth.OFF)
                
                if self.analytics_enabled:
                    depth_descriptions = {
                        AnalyticsDepth.MINIMAL: "minimal metrics (fastest)",
                        AnalyticsDepth.BASIC: "essential insights (recommended)",
                        AnalyticsDepth.FULL: "comprehensive analysis (detailed)"
                    }
                    desc = depth_descriptions.get(depth_enum, "unknown")
                    self.logger.info(f"✅ Enhanced Analytics enabled - {desc}")
                else:
                    self.logger.info("Enhanced Analytics disabled")
                    
            except Exception as e:
                self.logger.warning(f"⚠️ Failed to initialize analytics: {e}")
                self.analytics_enabled = False
        else:
            self.logger.info("Enhanced Analytics not available - install analytics components")
        
        # Initialize LLM
        self.llm_client = get_llm()
        
        # Initialize modular architecture if available and enabled
        self.use_modular = use_modular_architecture and MODULAR_ARCHITECTURE_AVAILABLE
        if self.use_modular:
            self.analysis_module = AnalysisModule()
            self.generation_module = GenerationModule()
            self.logger.info("✅ Using modular architecture (AnalysisModule, GenerationModule)")
        else:
            self.analysis_module = None
            self.generation_module = None
            if use_modular_architecture and not MODULAR_ARCHITECTURE_AVAILABLE:
                self.logger.warning("⚠️ Modular architecture requested but not available - using legacy services")
            else:
                self.logger.info("Using legacy direct service calls")

    def remove_location_recursively(self, obj):
        """Recursively remove location and redundant keys from AST"""
        if isinstance(obj, dict):
            cleaned = {}
            # Remove verbose/redundant fields that add no semantic value
            skip_keys = [
                'location', 'comment',  # Location info
                'compilationUnit',  # Repeated in every node
                'line', 'column',  # Location coordinates
                'symbol', 'symbolName',  # Terminal node metadata (we'll simplify terminals anyway)
            ]
            for key, value in obj.items():
                if key not in skip_keys:
                    cleaned[key] = self.remove_location_recursively(value)
            return cleaned
        elif isinstance(obj, list):
            return [self.remove_location_recursively(item) for item in obj]
        else:
            return obj
    
    def simplify_ast_for_llm(self, ast_node, max_depth=8, current_depth=0, parent_type=None):
        """
        Simplify AST with SMART depth limiting that preserves control flow.
        This dramatically reduces token count while preserving semantic information.
        
        Args:
            ast_node: AST node (dict or list)
            max_depth: Maximum depth for data structures (default 8)
            current_depth: Current depth in traversal
            parent_type: Type of parent node (for context)
            
        Returns:
            Simplified AST with only essential structure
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
        
        # Node types to skip (noise)
        # NOTE: We keep word, integer, string, cobolWord as they contain semantic info
        skip_types = {
            # Punctuation
            ".", ",", ";", "(", ")", "[", "]", "{", "}", 
            # Operators
            "=", "+", "-", "*", "/", "<", ">",
            # Metadata
            "levelNumber", "rounded", "true", "false",
            # Picture components (merged into parent)
            "picture_9", "picture_edit", "picture_x"
            # REMOVED: word, integer, string, cobolWord (needed for IR conversion)
        }
        
        # Determine effective max depth based on node type
        if isinstance(ast_node, dict):
            node_type = ast_node.get("type", "")
            
            # Skip noise nodes
            if node_type in skip_types:
                return None
            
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
            # At max depth, return just the type
            if isinstance(ast_node, dict):
                return {"type": ast_node.get("type", "unknown"), "...": f"truncated at depth {current_depth}"}
            return "..."
        
        if isinstance(ast_node, dict):
            node_type = ast_node.get("type", "")
            
            # Skip terminal nodes entirely - they're too verbose
            if node_type == "terminal":
                # Keep only essential info: type and text
                return {
                    "type": "terminal",
                    "text": ast_node.get("text", "")[:50]  # Limit text length
                }
            
            # For non-terminal nodes, keep type and children
            simplified = {
                "type": node_type
            }
            
            # Process children
            children = ast_node.get("children", [])
            if children:
                simplified_children = []
                for child in children:
                    simplified_child = self.simplify_ast_for_llm(
                        child, max_depth, current_depth + 1, parent_type=node_type
                    )
                    if simplified_child:
                        simplified_children.append(simplified_child)
                if simplified_children:
                    simplified["children"] = simplified_children
            
            # Keep only essential non-child fields (like name, value, etc.)
            essential_fields = ["name", "value", "programName", "dataName"]
            for field in essential_fields:
                if field in ast_node:
                    simplified[field] = ast_node[field]
            
            return simplified
            
        elif isinstance(ast_node, list):
            simplified_list = []
            for item in ast_node:
                simplified_item = self.simplify_ast_for_llm(item, max_depth, current_depth, parent_type)
                if simplified_item:
                    simplified_list.append(simplified_item)
            return simplified_list if simplified_list else None
        else:
            return ast_node

    def count_tokens(self, text: str, model_name: str = "gpt-4o") -> int:
        """Count tokens in text using tiktoken"""
        try:
            encoding = tiktoken.encoding_for_model(model_name)
            return len(encoding.encode(text))
        except Exception as e:
            self.logger.warning(f"Could not find encoding for {model_name}, using cl100k_base: {e}")
            encoding = tiktoken.get_encoding("cl100k_base")
            return len(encoding.encode(text))

    def process_single_block(
        self,
        block: Dict[str, Any],
        block_analysis: str,
        global_context: dict,
        idioms_map: dict,
        llm,
        block_idx: int = 1,
        debug_dir: str = ".",
        method_constraints: Dict[str, Any] = None
    ) -> str:
        """
        Process a single COBOL block using LLM conversion
        
        Args:
            block: Block dict with AST and metadata
            block_analysis: Hierarchical block analysis string
            global_context: Global COBOL context
            idioms_map: COBOL-to-Java idioms mapping
            llm: Language model instance
            block_idx: Block index for logging
            
        Returns:
            Java code string
        """
        self.logger.info(f"Processing block {block_idx}...")
        start_time = time.time()
        
        # Extract and clean AST
        cobol_ast = block.get('body', block)
        original_ast = cobol_ast  # Keep reference to original
        
        if isinstance(cobol_ast, dict):
            # First remove location/comment keys
            cobol_ast = self.remove_location_recursively(cobol_ast)
            
            # SAVE CLEANED AST (location/comments removed)
            if hasattr(self, '_current_conversion_id') and hasattr(self, '_current_output_dir'):
                try:
                    cleaned_ast_dir = Path(self._current_output_dir) / "analysis" / self._current_conversion_id / "ast"
                    cleaned_ast_dir.mkdir(parents=True, exist_ok=True)
                    cleaned_ast_path = cleaned_ast_dir / f"block_{block_idx}_cleaned.json"
                    with open(cleaned_ast_path, 'w', encoding='utf-8') as f:
                        json.dump(cobol_ast, f, indent=2)
                    self.logger.info(f"✅ Saved CLEANED AST (locations removed): {cleaned_ast_path}")
                except Exception as e:
                    self.logger.warning(f"Failed to save cleaned AST: {e}")
            
            # Then simplify AST by removing verbose terminal nodes
            cobol_ast = self.simplify_ast_for_llm(cobol_ast, max_depth=6)
            
            # SAVE SIMPLIFIED AST (ready for LLM)
            if hasattr(self, '_current_conversion_id') and hasattr(self, '_current_output_dir'):
                try:
                    simplified_ast_dir = Path(self._current_output_dir) / "analysis" / self._current_conversion_id / "ast"
                    simplified_ast_dir.mkdir(parents=True, exist_ok=True)
                    simplified_ast_path = simplified_ast_dir / f"block_{block_idx}_simplified.json"
                    with open(simplified_ast_path, 'w', encoding='utf-8') as f:
                        json.dump(cobol_ast, f, indent=2)
                    self.logger.info(f"✅ Saved SIMPLIFIED AST (LLM-ready): {simplified_ast_path}")
                except Exception as e:
                    self.logger.warning(f"Failed to save simplified AST: {e}")
        
        # Build LLM prompt
        prompt = f'''
        You are an expert COBOL-to-Java code conversion assistant with deep understanding of COBOL execution semantics.

        ## Context
        You are provided with:
        1. **COBOL AST JSON** -> Represents the parsed structure of COBOL code (PROGRAM-ID, divisions, PROCEDURE DIVISION, PERFORM, IF/ELSE, etc.).
        2. **Hierarchical Block Analysis** -> Expert semantic analysis showing step-by-step execution flow and COBOL-specific behaviors.
        3. **COBOL-to-Java Idioms Mapping** -> A comprehensive mapping of COBOL constructs to their Java equivalents, best practices, and few-shot examples.
        4. **Global Context** -> Global variables, COPY statements, and file references for resolving missing references.

        Your task is to:
        - Read the COBOL AST structure for syntactic accuracy.
        - **USE THE HIERARCHICAL BLOCK ANALYSIS AS YOUR PRIMARY SEMANTIC GUIDE** - it provides expert understanding of what each block and sub-block does step-by-step.
        - Convert into **idiomatic Java code**, preserving COBOL intent and execution semantics.
        - Use the provided idioms strictly for translation consistency.
        - Resolve missing references using the global context.

        ---

        ### **HIERARCHICAL BLOCK ANALYSIS (Your Primary Semantic Guide)**:
        {block_analysis}

        ### **Conversion Guidelines (Follow the Block Analysis for Semantic Understanding)**
        - **Use the block analysis above to understand the PURPOSE and EXECUTION FLOW of each operation before converting**
        - **PROGRAM-ID -> Java class**
            - PROGRAM-ID name becomes Java class name (PascalCase)
            - IDENTIFICATION DIVISION -> class header/documentation
            - DATA DIVISION -> class fields
            - PROCEDURE DIVISION -> methods
        - **DATA DIVISION -> Class Fields**
            - WORKING-STORAGE SECTION -> private fields
            - **CRITICAL: Preserve COBOL field names exactly (uppercase with hyphens removed or kept as-is)**
                - COBOL field "WS-TOTAL" -> Java field "WS_TOTAL" or "WSTOTAL" (not "wsTotal")
                - COBOL field "CUSTOMER-ID" -> Java field "CUSTOMER_ID" or "CUSTOMERID" (not "customerId")
                - This ensures test harness can set fields via reflection using input JSON keys
                - **IMPORTANT: Use the actual field names from the COBOL AST, not examples!**
            - PIC 9(n) -> int or long (based on size)
            - PIC X(n) -> String
            - PIC 9(n)V9(m) -> double or BigDecimal
            - OCCURS -> array or List
        - **PROCEDURE DIVISION -> Methods**
            - **CRITICAL: Make all PROCEDURE DIVISION methods PUBLIC (not private)**
                - This allows test harness to invoke methods via reflection
                - Example: "public void mainPara()" not "private void mainPara()"
            - PERFORM -> method calls or loops
            - IF/ELSE -> if/else statements
            - EVALUATE -> switch or if-else chain
            - MOVE -> assignment
            - COMPUTE -> arithmetic expressions
        - **DISPLAY Statement -> System.out.println**
            - **CRITICAL: Format numeric outputs to match COBOL PIC format**
                - PIC 9(3) displays as 3 digits with leading zeros: "095", "082", "060"
                - Use String.format("%03d", value) for PIC 9(3) fields
                - Use String.format("%0nd", value) for PIC 9(n) fields where n is the field width
                - Example: If COBOL has "DISPLAY WS-TOTAL" and WS-TOTAL is PIC 9(5), use: System.out.println(String.format("%05d", WS_TOTAL));
                - **IMPORTANT: Use actual field names and messages from the COBOL AST, not generic examples!**
        - **File I/O**
            - SELECT/OPEN/READ/WRITE/CLOSE -> Java file I/O classes
            - Use BufferedReader/BufferedWriter for file operations
        - **CALL -> Method Calls**
            - CALL program-name -> method calls
            - CALL USING -> method calls with parameters

        ### Input COBOL AST (Syntactic Structure):
        {json.dumps(cobol_ast, indent=2)}

        ### Idioms Mapping:
        {json.dumps(idioms_map, indent=2)}

        ### Global Context:
        {json.dumps(global_context, indent=2)}

        ### Variable Registry Method Constraints:
        {self._format_method_constraints(method_constraints)}

        ### Output Requirements:
        Generate a complete, working Java class that converts the COBOL program above. You MUST:
        
        1. **Extract the actual PROGRAM-ID** from the AST and use it as the Java class name (convert to PascalCase)
           - Look for "program_name" field or search for "PROGRAM-ID" in the identificationDivision
        
        2. **Extract actual DATA DIVISION fields** from the AST and create corresponding Java class fields
           - Look for dataDescriptionEntry nodes in workingStorageSection, fileSection, linkageSection
           - Preserve COBOL field names in uppercase (e.g., "WS-TOTAL" becomes WS_TOTAL)
           - Use correct Java types based on PIC clauses
        
        3. **Extract actual PROCEDURE DIVISION logic** from the AST and convert to Java methods
           - Look for paragraph nodes and their statement children
           - Convert each COBOL statement to equivalent Java code
           - Use actual field names, paragraph names, and file names from the AST
        
        4. **DO NOT output template code or placeholder examples**
           - DO NOT use "ActualProgramNameFromAST" - use the real program name
           - DO NOT use "actualParagraphName()" - use real paragraph names
           - DO NOT output comments like "// Example:" or "// Use actual..."
        
        Generate only the converted Java code. No explanations, no templates, no placeholders.

        **CRITICAL INSTRUCTIONS**:
        1. **USE THE ACTUAL COBOL AST DATA** - The AST above contains the real program structure, field names, and logic. Do NOT use generic examples from this prompt template.
        2. **Extract the actual PROGRAM-ID** from the AST (look for "program_name" or "programUnit" -> "name" field) and use it as the Java class name.
        3. **Extract actual field names** from the AST's DATA DIVISION (look for "dataDescriptionEntry" nodes with "dataName" children).
        4. **Extract actual PROCEDURE DIVISION logic** from the AST's control flow (look for "paragraph", "statement" nodes).
        5. Use the hierarchical block analysis above to understand the semantic intent of each operation.
        6. The analysis provides expert COBOL knowledge about execution flow, variable scoping, and implicit behaviors.
        7. Convert each step according to its semantic purpose as described in the analysis.

        Do not include any markdown formatting, backticks, or repeated comments in your output.
        Only output valid Java code corresponding to the provided AST and semantic analysis.
        **DO NOT use the example field names (SCORE, GRADE) or example class names (ProgramName) from this template - use the ACTUAL data from the COBOL AST!**

        '''
        
        prompt_tokens = self.count_tokens(prompt)
        self.logger.info(f"Block {block_idx}: Prompt built - ~{prompt_tokens:,} tokens")
        
        # Check if prompt is too large and reduce if needed
        # Use a lower threshold to account for rate limits (30K TPM limit)
        max_tokens = min(get_config('thresholds.tokens.block_token_threshold', 40000), 25000)
        if prompt_tokens > max_tokens:
            self.logger.warning(f"Block {block_idx}: Prompt too large ({prompt_tokens:,} tokens), reducing size...")
            prompt = self._reduce_prompt_size(prompt, max_tokens, cobol_ast, idioms_map, global_context)
            prompt_tokens = self.count_tokens(prompt)
            self.logger.info(f"Block {block_idx}: Reduced prompt to ~{prompt_tokens:,} tokens")
        
        # Send to LLM
        self.logger.info(f"Block {block_idx}: Sending to LLM...")
        llm_start_time = time.time()
        
        try:
            # Save debug prompt
            debug_prompt_path = Path(debug_dir) / f"prompt_block_{block_idx}.txt"
            debug_prompt_path.parent.mkdir(parents=True, exist_ok=True)
            debug_prompt_path.write_text(prompt, encoding='utf-8')
            
            # Log LLM call details
            from utils.system_logging import log_system_event
            from utils.detailed_trace_logging import add_file_to_details
            
            log_system_event(
                component="services.conversion",
                event_type="LLM_CALL_STARTED",
                message=f"LLM call for block {block_idx}",
                metadata={
                    "block_idx": block_idx,
                    "prompt_tokens": prompt_tokens,
                    "prompt_size_chars": len(prompt),
                    "debug_prompt_path": str(debug_prompt_path),
                },
                file_details=[
                    add_file_to_details(str(debug_prompt_path), role="llm_prompt", include_content=True),
                ],
            )
            
            # Call LLM using LangChain's invoke method with retry logic for rate limits
            from langchain_core.messages import HumanMessage, SystemMessage
            import time as time_module
            
            messages = [
                SystemMessage(content="You are an expert COBOL to Java code converter."),
                HumanMessage(content=prompt)
            ]
            
            # Retry logic for rate limits
            max_retries = 3
            retry_delay = 60  # Wait 60 seconds on rate limit
            response = None
            for attempt in range(max_retries):
                try:
                    response = llm.invoke(messages)
                    break
                except Exception as e:
                    error_str = str(e)
                    if "429" in error_str or "rate_limit" in error_str.lower() or "tokens per min" in error_str.lower():
                        if attempt < max_retries - 1:
                            self.logger.warning(f"Block {block_idx}: Rate limit hit, waiting {retry_delay}s before retry {attempt + 1}/{max_retries}...")
                            log_system_event(
                                component="services.conversion",
                                event_type="LLM_RATE_LIMIT",
                                message=f"Rate limit hit for block {block_idx}, retrying",
                                metadata={
                                    "block_idx": block_idx,
                                    "attempt": attempt + 1,
                                    "max_retries": max_retries,
                                    "retry_delay": retry_delay,
                                },
                                level=logging.WARNING,
                            )
                            time_module.sleep(retry_delay)
                            retry_delay *= 2  # Exponential backoff
                            continue
                    raise
            
            java_code = response.content if hasattr(response, 'content') else str(response)
            java_code_raw = java_code  # Keep raw for logging
            
            # Clean up markdown formatting if present
            if java_code.startswith("```java"):
                java_code = java_code[7:]
            if java_code.startswith("```"):
                java_code = java_code[3:]
            if java_code.endswith("```"):
                java_code = java_code[:-3]
            java_code = java_code.strip()
            
            llm_time = time.time() - llm_start_time
            total_time = time.time() - start_time
            
            # Save LLM response
            debug_response_path = Path(debug_dir) / f"response_block_{block_idx}.txt"
            debug_response_path.write_text(java_code_raw, encoding='utf-8')
            
            # Log LLM response
            log_system_event(
                component="services.conversion",
                event_type="LLM_CALL_COMPLETED",
                message=f"LLM call completed for block {block_idx}",
                metadata={
                    "block_idx": block_idx,
                    "llm_time": round(llm_time, 4),
                    "total_time": round(total_time, 4),
                    "response_size_chars": len(java_code),
                    "response_size_chars_raw": len(java_code_raw),
                    "debug_response_path": str(debug_response_path),
                },
                file_details=[
                    add_file_to_details(str(debug_response_path), role="llm_response", include_content=True),
                ],
            )
            
            # Validate generated code against Variable Registry constraints if available
            if method_constraints and self.use_variable_registry:
                self.logger.info(f"Block {block_idx}: Validating generated code against Variable Registry constraints...")
                validation_errors = []
                
                for method_name, constraint in method_constraints.items():
                    if method_name.lower() in java_code.lower():  # Simple check if method is in generated code
                        is_valid = validate_ai_generated_code(method_name, java_code, 
                                                            self.variable_registry_converter.variable_registry)
                        if not is_valid:
                            validation_errors.append(f"Method {method_name} violates Variable Registry constraints")
                
                if validation_errors:
                    self.logger.warning(f"Block {block_idx}: Variable Registry validation found {len(validation_errors)} issues:")
                    for error in validation_errors:
                        self.logger.warning(f"  - {error}")
                else:
                    self.logger.info(f"Block {block_idx}: Variable Registry validation passed")
            
            self.logger.info(f"Block {block_idx}: Conversion completed in {llm_time:.2f}s (total: {total_time:.2f}s)")
            
            return java_code
            
        except Exception as e:
            llm_time = time.time() - llm_start_time
            total_time = time.time() - start_time
            
            # Simple error handling - let LangChain handle retries
            self.logger.error(f"Block {block_idx}: LLM failed after {llm_time:.2f}s (total: {total_time:.2f}s)")
            self.logger.error(f"Block {block_idx}: Error: {str(e)}")
            
            # Check if it's a retryable error (rate limit, timeout, network)
            error_str = str(e).lower()
            is_retryable = any(keyword in error_str for keyword in ['rate limit', 'timeout', 'network', 'connection'])
            
            # If it's a retryable error, return error fallback
            if is_retryable:
                error_msg = error_response["error"]["message"]
                return f"""// Error processing block {block_idx}: {error_msg}
// Error Type: {error_type.value}
// Technical Details: {str(e)[:200]}
// Fallback: Manual conversion required
// 
// Suggestions:
{chr(10).join(f'// - {s}' for s in error_response['error'].get('suggestions', [])[:3])}
"""
            else:
                # Non-retryable error, raise it
                raise
    
    def _reduce_prompt_size(self, prompt: str, max_tokens: int, cobol_ast: dict, idioms_map: dict, global_context: dict) -> str:
        """
        Reduce prompt size by truncating or summarizing large components
        
        Args:
            prompt: Original prompt
            max_tokens: Maximum allowed tokens
            cobol_ast: COBOL AST
            idioms_map: Idioms mapping
            global_context: Global context
            
        Returns:
            Reduced prompt
        """
        # Calculate target size (leave room for system message and response)
        target_tokens = max_tokens - 2000  # Reserve 2000 tokens for system message and response
        
        # Start with base prompt (without large components)
        base_prompt = f'''
        You are an expert COBOL-to-Java code conversion assistant with deep understanding of COBOL execution semantics.

        ## Context
        You are provided with:
        1. **COBOL AST JSON** -> Represents the parsed structure of COBOL code (PROGRAM-ID, divisions, PROCEDURE DIVISION, PERFORM, IF/ELSE, etc.).
        2. **Hierarchical Block Analysis** -> Expert semantic analysis showing step-by-step execution flow and COBOL-specific behaviors.
        3. **COBOL-to-Java Idioms Mapping** -> A comprehensive mapping of COBOL constructs to their Java equivalents, best practices, and few-shot examples.
        4. **Global Context** -> Global variables, COPY statements, and file references for resolving missing references.

        Your task is to:
        - Read the COBOL AST structure for syntactic accuracy.
        - **USE THE HIERARCHICAL BLOCK ANALYSIS AS YOUR PRIMARY SEMANTIC GUIDE** - it provides expert understanding of what each block and sub-block does step-by-step.
        - Convert into **idiomatic Java code**, preserving COBOL intent and execution semantics.
        - Use the provided idioms strictly for translation consistency.
        - Resolve missing references using the global context.

        ---

        ### **HIERARCHICAL BLOCK ANALYSIS (Your Primary Semantic Guide)**:
        {{block_analysis}}

        ### **Conversion Guidelines (Follow the Block Analysis for Semantic Understanding)**
        - **Use the block analysis above to understand the PURPOSE and EXECUTION FLOW of each operation before converting**
        - **PROGRAM-ID -> Java class**
            - PROGRAM-ID name becomes Java class name (PascalCase)
            - IDENTIFICATION DIVISION -> class header/documentation
            - DATA DIVISION -> class fields
            - PROCEDURE DIVISION -> methods
        - **DATA DIVISION -> Class Fields**
            - WORKING-STORAGE SECTION -> private fields
            - **CRITICAL: Preserve COBOL field names exactly (uppercase)**
                - COBOL "WS-TOTAL" -> Java "WS_TOTAL" (not "wsTotal") for test harness compatibility
                - **CRITICAL: Use actual field names from the COBOL AST, not generic examples!**
            - PIC 9(n) -> int or long (based on size)
            - PIC X(n) -> String
            - PIC 9(n)V9(m) -> "Prefer BigDecimal for financial calculations (implied by V9 fields) to avoid floating-point errors." COBOL math is precise; Java double is not.
            - OCCURS -> array or List
        - **PROCEDURE DIVISION -> Methods**
            - **CRITICAL: Make methods PUBLIC (not private) for test harness reflection**
            - PERFORM -> method calls or loops. Remember that COBOL variables are global to the program. Ensure generated Java methods access the class-level fields (e.g., this.WS_TOTAL) rather than expecting local arguments, unless the analysis specifies parameters.
            - IF/ELSE -> if/else statements
            - EVALUATE -> switch or if-else chain
            - MOVE -> assignment
            - COMPUTE -> arithmetic expressions
        - **DISPLAY Statement -> System.out.println**
            - **CRITICAL: Format numeric outputs with leading zeros (PIC 9(3) -> String.format("%03d", value))**
        - **File I/O**
            - SELECT/OPEN/READ/WRITE/CLOSE -> Java file I/O classes
            - Use BufferedReader/BufferedWriter for file operations
        - **CALL -> Method Calls**
            - CALL program-name -> method calls
            - CALL USING -> method calls with parameters

        ### Input COBOL AST (Syntactic Structure):
        {{cobol_ast}}

        ### Idioms Mapping (Key constructs only):
        {{idioms_summary}}

        ### Global Context (Summary):
        {{global_context_summary}}

        ### Output Format:
        public class ProgramName {{
            // Class fields from DATA DIVISION
            private int field1;
            private String field2;
            
            public static void main(String[] args) {{
                // Main entry point
            }}
            
            // Methods from PROCEDURE DIVISION
        }}

        **IMPORTANT**: Use the hierarchical block analysis above to understand the semantic intent of each operation. The analysis provides expert COBOL knowledge about execution flow, variable scoping, and implicit behaviors. Convert each step according to its semantic purpose as described in the analysis.

        Do not include any markdown formatting, backticks, or repeated comments in your output.
        Only output valid Java code corresponding to the provided AST and semantic analysis.
        '''
        
        # Extract block_analysis from original prompt
        block_analysis_start = prompt.find("### **HIERARCHICAL BLOCK ANALYSIS")
        block_analysis_end = prompt.find("### **Conversion Guidelines")
        if block_analysis_start != -1 and block_analysis_end != -1:
            block_analysis = prompt[block_analysis_start:block_analysis_end].strip()
        else:
            block_analysis = "Block analysis not available"
        
        # Truncate AST to essential structure only
        ast_str = json.dumps(cobol_ast, indent=2)
        ast_tokens = self.count_tokens(ast_str)
        if ast_tokens > target_tokens * 0.5:  # If AST is more than 50% of target
            # Keep only top-level structure
            simplified_ast = {
                "type": cobol_ast.get("type", "unknown"),
                "children": cobol_ast.get("children", [])[:5]  # Keep only first 5 children
            }
            ast_str = json.dumps(simplified_ast, indent=2) + "\n... (AST truncated for size)"
        
        # Summarize idioms mapping (keep only essential ones)
        if isinstance(idioms_map, dict):
            # Keep only first 10 idioms
            idioms_summary = json.dumps(dict(list(idioms_map.items())[:10]), indent=2)
            if len(idioms_map) > 10:
                idioms_summary += "\n... (Additional idioms available but truncated for size)"
        else:
            idioms_summary = json.dumps(idioms_map, indent=2)
        
        # Summarize global context
        if isinstance(global_context, dict):
            global_context_summary = json.dumps(dict(list(global_context.items())[:5]), indent=2)
            if len(global_context) > 5:
                global_context_summary += "\n... (Additional context truncated for size)"
        else:
            global_context_summary = str(global_context)[:500] + "..." if len(str(global_context)) > 500 else str(global_context)
        
        # Build reduced prompt
        reduced_prompt = base_prompt.format(
            block_analysis=block_analysis,
            cobol_ast=ast_str,
            idioms_summary=idioms_summary,
            global_context_summary=global_context_summary
        )
        
        return reduced_prompt
    
    def _run_analytics_stage(
        self,
        conversion_id: str,
        stage_name: str,
        ir_data: Optional[Dict[str, Any]] = None,
        dependency_graph: Optional[Dict[str, Any]] = None,
        variable_registry: Optional[Dict[str, Any]] = None,
        cobol_ast: Optional[Dict[str, Any]] = None,
        java_code: Optional[str] = None,
        output_dir: Optional[Path] = None
    ) -> Optional[AnalyticsResults]:
        """
        Run tiered analytics at a specific pipeline stage.
        
        Args:
            conversion_id: Unique conversion identifier
            stage_name: Name of the pipeline stage
            ir_data: IR data if available
            dependency_graph: Dependency graph if available
            variable_registry: Variable registry if available
            cobol_ast: COBOL AST if available
            java_code: Generated Java code if available
            output_dir: Output directory for analytics reports
            
        Returns:
            Analytics results or None if analytics disabled
        """
        if not self.analytics_enabled or not self.analytics_service:
            return None
        
        try:
            # Log analytics execution with depth info
            depth_info = f"depth={self.analytics_depth}"
            self.logger.info(f"Running analytics for stage: {stage_name} [{depth_info}, conversion_id={conversion_id}]")
            
            # Skip expensive stages for minimal analytics
            if self.analytics_depth == "minimal" and stage_name in ["ast_parsing", "ir_conversion"]:
                self.logger.debug(f"Skipping {stage_name} analytics in minimal mode")
                return None
            
            # For basic analytics, only run essential analysis
            if self.analytics_depth == "basic" and stage_name == "java_generation":
                # Skip Java code analysis in basic mode to save time
                java_code = None
            
            analytics_results = self.analytics_service.analyze_conversion_pipeline(
                conversion_id=f"{conversion_id}_{stage_name}",
                ir_data=ir_data,
                dependency_graph=dependency_graph,
                variable_registry=variable_registry,
                cobol_ast=cobol_ast,
                java_code=java_code,
                output_dir=output_dir
            )
            
            if analytics_results:
                components_count = len(analytics_results.components_analyzed)
                risks_count = len(analytics_results.risks)
                recommendations_count = len(analytics_results.recommendations)
                
                self.logger.info(f"Analytics completed for {stage_name}: "
                               f"{components_count} components, "
                               f"{risks_count} risks, "
                               f"{recommendations_count} recommendations")
                
                # Log key insights based on depth
                if analytics_results.risks:
                    high_risks = [r for r in analytics_results.risks if r.get('severity') in ['high', 'critical']]
                    if high_risks:
                        self.logger.warning(f"Analytics found {len(high_risks)} high/critical risks in {stage_name}")
                
                # Only log recommendations for basic+ analytics
                if self.analytics_depth in ["basic", "full"] and analytics_results.recommendations:
                    self.logger.info(f"Analytics generated {recommendations_count} optimization recommendations")
            
            return analytics_results
            
        except Exception as e:
            self.logger.error(f"Analytics failed for stage {stage_name}: {e}")
            return None
    
    def set_analytics_depth(self, depth: str) -> bool:
        """
        Set analytics depth level.
        
        Args:
            depth: Analytics depth - "minimal", "basic", "full", or "off"
            
        Returns:
            True if depth was successfully set, False otherwise
        """
        if not ANALYTICS_AVAILABLE:
            self.logger.warning("Enhanced Analytics not available - install analytics components")
            return False
        
        try:
            depth_map = {
                "minimal": AnalyticsDepth.MINIMAL,
                "basic": AnalyticsDepth.BASIC,
                "full": AnalyticsDepth.FULL,
                "off": AnalyticsDepth.OFF
            }
            depth_enum = depth_map.get(depth.lower())
            if not depth_enum:
                self.logger.error(f"Invalid analytics depth: {depth}. Use 'minimal', 'basic', 'full', or 'off'")
                return False
            
            # Update global configuration
            if set_analytics_depth:
                set_analytics_depth(depth_enum)
            
            # Update service state
            self.analytics_depth = depth
            self.analytics_enabled = (depth_enum != AnalyticsDepth.OFF)
            
            if not self.analytics_service:
                self.analytics_service = get_analytics_service()
            
            depth_descriptions = {
                AnalyticsDepth.MINIMAL: "minimal metrics (fastest)",
                AnalyticsDepth.BASIC: "essential insights (recommended)",
                AnalyticsDepth.FULL: "comprehensive analysis (detailed)",
                AnalyticsDepth.OFF: "disabled"
            }
            desc = depth_descriptions.get(depth_enum, "unknown")
            self.logger.info(f"✅ Analytics depth set to: {desc}")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to set analytics depth: {e}")
            return False
    
    def get_analytics_depth(self) -> str:
        """Get current analytics depth level."""
        return self.analytics_depth
    
    def is_analytics_enabled(self) -> bool:
        """Check if enhanced analytics is enabled."""
        return self.analytics_enabled and self.analytics_service is not None
    
    def is_basic_analytics_enabled(self) -> bool:
        """Check if basic analytics is enabled (always true except for 'off' mode)."""
        return self.analytics_depth != "off"
    
    def is_advanced_analytics_enabled(self) -> bool:
        """Check if advanced analytics features are enabled."""
        return self.analytics_depth == "full"
    
    def get_analytics_summary(self, conversion_id: str) -> Optional[Dict[str, Any]]:
        """
        Get analytics summary for a conversion.
        
        Args:
            conversion_id: Conversion identifier
            
        Returns:
            Analytics summary or None if analytics disabled
        """
        if not self.analytics_enabled or not self.analytics_service:
            return None
        
        try:
            return self.analytics_service.get_analytics_summary(conversion_id)
        except Exception as e:
            self.logger.error(f"Failed to get analytics summary: {e}")
            return None

    def extract_setup_statements_cobol(self, blocks_list: List[Dict[str, Any]], context_label: str = "") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Extract only COPY statements and FILE definitions for batching
        
        Args:
            blocks_list: List of COBOL blocks
            context_label: Label for logging context
            
        Returns:
            Tuple of (setup_blocks, remaining_blocks)
        """
        setup_types = {'copyStatement', 'fileDescriptionEntry', 'fileControlParagraph'}
        
        setup_blocks = []
        remaining_blocks = []
        setup_details = []
        
        for block in blocks_list:
            block_type = block.get('type', '')
            block_name = block.get('name', 'unnamed')
            
            if block_type in setup_types:
                setup_blocks.append(block)
                setup_details.append(f"{block_type}({block_name})")
            else:
                remaining_blocks.append(block)
        
        if setup_blocks:
            self.logger.info(f"{context_label}: Found {len(setup_blocks)} setup statements to batch:")
            for detail in setup_details:
                self.logger.info(f"    |- {detail}")
            self.logger.info(f"{context_label}: Remaining {len(remaining_blocks)} blocks for individual processing")
        else:
            self.logger.info(f"{context_label}: No setup statements found, processing {len(remaining_blocks)} blocks normally")
        
        return setup_blocks, remaining_blocks

    def process_setup_statements_batch(
        self,
        setup_blocks: List[Dict[str, Any]],
        global_context: dict,
        idioms_map: dict,
        llm,
        debug_dir: str = "."
    ) -> str:
        """
        Process setup statements in single LLM call
        
        Args:
            setup_blocks: List of setup statement blocks
            global_context: Global COBOL context
            idioms_map: COBOL-to-Java idioms mapping
            llm: Language model instance
            debug_dir: Debug directory
            
        Returns:
            Java setup code string
        """
        if not setup_blocks:
            return ""
        
        batch_start_time = time.time()
        self.logger.info(f"Starting setup batch processing...")
        self.logger.info(f"Batching {len(setup_blocks)} setup statements:")
        
        # Log each statement being batched
        combined_ast = []
        block_types = []
        for i, block in enumerate(setup_blocks, 1):
            block_type = block.get('type', 'Unknown')
            block_name = block.get('name', f'statement_{i}')
            ast_size = len(str(block.get('body', '')))
            
            self.logger.info(f"    {i}. {block_type} '{block_name}' ({ast_size} chars)")
            
            combined_ast.append(block.get('body', block))
            block_types.append(block_type)
        
        # Build batch prompt
        prompt = f'''
You are converting {len(setup_blocks)} COBOL setup statements to Java initialization code.
These are configuration statements that should be processed together.

Statement Types: {block_types}

Combined AST Data:
{json.dumps(combined_ast, indent=2)}

Global Context:
{json.dumps(global_context, indent=2)}

Idioms Mapping:
{json.dumps(idioms_map, indent=2)}

Conversion Rules:
- COPY statements -> import statements or included code
- FILE definitions -> file configuration classes
- FILE-CONTROL -> file connection setup

Output: Clean Java setup code only (no markdown, no explanations).
'''
        
        prompt_tokens = self.count_tokens(prompt)
        self.logger.info(f"Setup batch prompt - {len(prompt):,} chars, ~{prompt_tokens:,} tokens")
        
        # Send to LLM
        self.logger.info(f"Sending setup batch to LLM...")
        llm_start_time = time.time()
        
        try:
            # Call LLM using LangChain's invoke method
            from langchain_core.messages import HumanMessage, SystemMessage
            
            messages = [
                SystemMessage(content="You are an expert COBOL to Java code converter."),
                HumanMessage(content=prompt)
            ]
            
            response = llm.invoke(messages)
            result = response.content if hasattr(response, 'content') else str(response)
            result = result.strip()
            
            # Clean markdown code block syntax
            if result.startswith("```java"):
                result = result[7:]
            if result.startswith("```"):
                result = result[3:]
            if result.endswith("```"):
                result = result[:-3]
            result = result.strip()
            
            llm_time = time.time() - llm_start_time
            total_time = time.time() - batch_start_time
            
            self.logger.info(f"Setup batch completed in {llm_time:.2f}s (total: {total_time:.2f}s)")
            self.logger.info(f"Generated {len(result)} chars of setup code")
            
            return result
            
        except Exception as e:
            llm_time = time.time() - llm_start_time
            total_time = time.time() - batch_start_time
            
            self.logger.error(f"Setup batch failed after {llm_time:.2f}s (total: {total_time:.2f}s)")
            self.logger.error(f"Error: {str(e)}")
            
            # Return fallback
            return f"// Error processing setup batch: {str(e)}\n// Fallback: Manual conversion required"

    def process_large_block_with_on_demand_summaries(
        self,
        block: Dict[str, Any],
        parent_number: str,
        context_blocks: List[Dict[str, Any]],
        cobol_code: str,
        global_context: dict,
        idioms_map: dict,
        llm,
        block_idx: int = 1,
        max_depth: int = 2,
        debug_dir: str = ".",
        method_constraints: Dict[str, Any] = None
    ) -> str:
        """
        Enhanced large block processing with on-demand child summaries and hierarchical decomposition
        
        Args:
            block: Parent block that exceeds token limits
            parent_number: Parent block number (e.g., "1")
            context_blocks: Complete context JSON blocks
            cobol_code: Complete COBOL source code
            global_context: Global COBOL context
            idioms_map: COBOL-to-Java idioms mapping
            llm: Language model instance
            block_idx: Block index for logging
            max_depth: Maximum decomposition depth
            debug_dir: Debug directory
            
        Returns:
            Combined Java code string
        """
        # Calculate current depth from parent_number (count dots)
        current_depth = parent_number.count('.')
        
        if current_depth >= max_depth:
            self.logger.warning(f"Block {parent_number}: Max depth ({max_depth}) reached, processing as single block")
            return self.process_single_block(
                block,
                f"Deep block {parent_number}",
                global_context,
                idioms_map,
                llm,
                block_idx,
                debug_dir,
                method_constraints
            )
        
        self.logger.info(f"Block {block_idx}: Generating child summaries on-demand...")
        decomp_start_time = time.time()
        
        # Generate child summaries only when needed
        child_summaries = self.block_analysis_service.decompose_large_block(
            context_blocks=context_blocks,
            cobol_code=cobol_code,
            parent_block=block,
            parent_number=parent_number,
            target_level=1
        )
        
        summary_time = time.time() - decomp_start_time
        self.logger.info(f"Block {block_idx}: Child summaries completed in {summary_time:.2f}s")
        
        if not child_summaries:
            self.logger.warning(f"Block {block_idx}: No children found, processing as single block")
            return self.process_single_block(
                block,
                f"Large block {block_idx}",
                global_context,
                idioms_map,
                llm,
                block_idx,
                debug_dir,
                method_constraints
            )
        
        # Process each child with its generated summary
        self.logger.info(f"Block {block_idx}: Processing {len(child_summaries)} children for conversion...")
        child_results = []
        child_blocks = self.get_child_blocks(block)
        
        self.logger.info(f"Block {block_idx}: Found {len(child_blocks)} AST children, {len(child_summaries)} summary children")
        
        # Pre-process child blocks to extract setup statements
        self.logger.info(f"CHILD PRE-PROCESSING: Analyzing child blocks for setup statements...")
        child_setup_blocks, remaining_child_blocks = self.extract_setup_statements_cobol(child_blocks, f"CHILD-{parent_number}")
        
        # Process child setup statements first (if any)
        if child_setup_blocks:
            self.logger.info(f"CHILD PHASE 1: Processing setup statements batch for block {parent_number}...")
            child_setup_code = self.process_setup_statements_batch(
                child_setup_blocks,
                global_context,
                idioms_map,
                llm,
                debug_dir
            )
            child_results.append(f"// Child setup statements for block {parent_number}\n{child_setup_code}")
            self.logger.info(f"CHILD PHASE 1 COMPLETE: Setup batch added for block {parent_number}")
        else:
            self.logger.info(f"CHILD PHASE 1 SKIPPED: No child setup statements found for block {parent_number}")
        
        self.logger.info(f"CHILD PHASE 2: Processing {len(remaining_child_blocks)} individual child blocks...")
        
        conversion_start_time = time.time()
        for i, child_block in enumerate(remaining_child_blocks):
            # Find original child index for proper summary lookup
            original_child_idx = child_blocks.index(child_block) + 1
            child_number = f"{parent_number}.{original_child_idx}"
            child_summary = child_summaries.get(child_number, f"Child block {child_number}")
            
            self.logger.info(f"Block {block_idx}: Converting remaining child {i+1}/{len(remaining_child_blocks)} ({child_number})...")
            
            # Check token count for child block
            child_ast = child_block.get('body', child_block)
            test_prompt = f"Convert COBOL AST: {json.dumps(child_ast, indent=2)} with analysis: {child_summary}"
            child_token_count = self.count_tokens(test_prompt)
            
            self.logger.info(f"Child {child_number}: {child_token_count:,} tokens")
            
            child_start_time = time.time()
            
            # Decompose child if it exceeds token limit
            if child_token_count > get_config('thresholds.tokens.child_token_limit', 40000):
                self.logger.info(f"Child {child_number}: Exceeds 40K tokens, decomposing further...")
                child_code = self.process_large_block_with_on_demand_summaries(
                    child_block,
                    child_number,
                    context_blocks,
                    cobol_code,
                    global_context,
                    idioms_map,
                    llm,
                    f"{block_idx}.{i+1}",
                    max_depth,
                    debug_dir,
                    method_constraints
                )
            else:
                self.logger.info(f"Child {child_number}: Within limits, processing normally...")
                child_code = self.process_single_block(
                    child_block,
                    child_summary,
                    global_context,
                    idioms_map,
                    llm,
                    f"{block_idx}.{i+1}",
                    debug_dir,
                    method_constraints
                )
            
            child_results.append(child_code)
            
            child_time = time.time() - child_start_time
            self.logger.info(f"Block {block_idx}: Child {i+1} completed in {child_time:.2f}s")
        
        conversion_time = time.time() - conversion_start_time
        total_time = time.time() - decomp_start_time
        
        self.logger.info(f"Block {block_idx}: Child processing completed in {conversion_time:.2f}s (total: {total_time:.2f}s)")
        
        # Combine results
        return self.combine_child_results(child_results, block, parent_number)

    def get_child_blocks(self, parent_block: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract child blocks from a parent block
        
        Args:
            parent_block: Parent block dict with 'body' containing AST structure
            
        Returns:
            List of child blocks with same structure as top-level blocks
        """
        child_blocks = []
        
        # Get the parent's AST body (where children live)
        parent_ast_body = parent_block.get('body', {})
        
        if not isinstance(parent_ast_body, dict):
            return child_blocks
        
        # Look for children in different possible locations in AST
        ast_children = None
        
        # Check all possible child container fields for COBOL constructs
        child_container_fields = [
            'body',
            'children',
            'statements',
            'paragraphs',
            'sections',
            'dataItems',
            'fileDescriptions',
            'items'
        ]
        
        for child_field in child_container_fields:
            if child_field in parent_ast_body:
                field_value = parent_ast_body[child_field]
                
                # Handle list fields (multiple children)
                if isinstance(field_value, list) and len(field_value) > 0:
                    # Check if contains AST nodes
                    if any(isinstance(item, dict) and 'type' in item for item in field_value):
                        ast_children = field_value
                        break
                
                # Handle single child fields
                elif isinstance(field_value, dict) and 'type' in field_value:
                    ast_children = [field_value]  # Convert single child to list
                    break
        
        # Process each child AST node
        if ast_children:
            for idx, child_ast in enumerate(ast_children):
                if isinstance(child_ast, dict):
                    # Extract metadata from child AST
                    child_block = {
                        'block_id': f"{parent_block.get('block_id', 'unknown')}_child_{idx + 1}",
                        'type': child_ast.get('type', 'Unknown'),
                        'name': self._extract_name_from_ast(child_ast),
                        'start_line': self._extract_start_line(child_ast),
                        'end_line': self._extract_end_line(child_ast),
                        'contains': self._extract_contains_info(child_ast),
                        'body': child_ast,  # Preserve original AST structure
                        'parent_id': parent_block.get('block_id'),
                        'level': parent_block.get('level', 0) + 1
                    }
                    child_blocks.append(child_block)
        
        return child_blocks

    def _extract_name_from_ast(self, ast_node: Dict[str, Any]) -> str:
        """Extract name from AST node"""
        # Try common name fields
        for name_field in ['name', 'programName', 'paragraphName', 'sectionName', 'dataName']:
            if name_field in ast_node:
                return ast_node[name_field]
        
        # Fallback to type-based naming
        node_type = ast_node.get('type', 'unknown')
        return node_type.lower().replace('cobol', '')

    def _extract_start_line(self, ast_node: Dict[str, Any]) -> Optional[int]:
        """Extract start line from AST node"""
        # Check for line information in various locations
        if 'line' in ast_node:
            return ast_node['line']
        if 'startLine' in ast_node:
            return ast_node['startLine']
        if 'location' in ast_node:
            location = ast_node['location']
            if isinstance(location, dict):
                return location.get('line_start') or location.get('start_line')
        return None

    def _extract_end_line(self, ast_node: Dict[str, Any]) -> Optional[int]:
        """Extract end line from AST node"""
        # Check for line information in various locations
        if 'endLine' in ast_node:
            return ast_node['endLine']
        if 'location' in ast_node:
            location = ast_node['location']
            if isinstance(location, dict):
                return location.get('line_end') or location.get('end_line')
        return None

    def _extract_contains_info(self, ast_node: Dict[str, Any]) -> List[str]:
        """Extract contains information from AST node"""
        # If node has children, list their types
        if 'children' in ast_node and isinstance(ast_node['children'], list):
            return [child.get('type', 'Unknown') for child in ast_node['children'] if isinstance(child, dict)]
        if 'body' in ast_node and isinstance(ast_node['body'], list):
            return [child.get('type', 'Unknown') for child in ast_node['body'] if isinstance(child, dict)]
        return []

    def combine_child_results(
        self,
        child_results: List[str],
        parent_block: Dict[str, Any],
        parent_number: str
    ) -> str:
        """
        Combine child block conversion results into a single coherent code block
        
        Args:
            child_results: List of Java code strings from child blocks
            parent_block: Original parent block dict
            parent_number: Parent block number (e.g., "1")
            
        Returns:
            Combined Java code string
        """
        if not child_results:
            return "// No child results to combine"
        
        # Get parent block info
        parent_type = parent_block.get('type', 'Unknown')
        parent_name = parent_block.get('name', 'unnamed')
        
        # Start with header comment
        combined_lines = [
            f"// Combined Java code from {len(child_results)} child blocks",
            f"// Parent Block {parent_number}: {parent_type} '{parent_name}'",
            f"// Generated using conversion-aware decomposition",
            ""
        ]
        
        # Add each child result with clear separation
        for i, child_code in enumerate(child_results):
            if child_code and child_code.strip():
                # Add child header
                combined_lines.extend([
                    f"// --- Child Block {parent_number}.{i+1} ---",
                    child_code.strip(),
                    ""
                ])
        
        # Add footer comment
        combined_lines.extend([
            f"// End of combined block {parent_number}",
            ""
        ])
        
        return "\n".join(combined_lines)

    def _format_method_constraints(self, method_constraints: Dict[str, Any]) -> str:
        """Format Variable Registry method constraints for LLM prompt"""
        if not method_constraints:
            return "No method constraints available (Variable Registry not used)"
        
        formatted_constraints = []
        formatted_constraints.append("**CRITICAL: Variable Registry Method Signature Constraints**")
        formatted_constraints.append("The following method signatures MUST be used exactly as specified:")
        formatted_constraints.append("")
        
        for method_name, constraint in method_constraints.items():
            formatted_constraints.append(f"**Method: {method_name}**")
            formatted_constraints.append(f"Signature: {constraint['signature']}")
            formatted_constraints.append("Variable Access Rules:")
            
            for cobol_var, java_path in constraint['access_paths'].items():
                formatted_constraints.append(f"  - To access COBOL variable '{cobol_var}', use: {java_path}")
            
            formatted_constraints.append("")
            formatted_constraints.append(constraint['constraint_instruction'])
            formatted_constraints.append("")
        
        return "\n".join(formatted_constraints)

    def run_conversion_pipeline(
        self,
        conversion_id: str,
        cobol_script: str,
        script_path: str,
        idioms_path: str = None,
        output_path: str = None,
        visualize_ast: bool = False,
        debug_structure: bool = False,
        project_dir: str = None,
        ast_json_path: str = None,
        blocks_json_path: str = None,
        ast_html_path: str = None,
        debug_dir: str = None
    ) -> Dict[str, Any]:
        """
        Run complete COBOL to Java conversion pipeline
        
        Args:
            conversion_id: Unique conversion ID for traceability
            cobol_script: COBOL source code
            script_path: Path to COBOL file
            idioms_path: Path to idioms mapping JSON
            output_path: Path to output Java file
            visualize_ast: Generate AST visualization
            debug_structure: Print debug information
            project_dir: Project directory
            ast_json_path: Path to save AST JSON
            blocks_json_path: Path to save blocks JSON
            ast_html_path: Path to save AST HTML
            debug_dir: Debug directory
            
        Returns:
            Dictionary with conversion results
        """
        start_time = time.time()
        self.logger.info(f"Starting COBOL to Java conversion pipeline [conversion_id={conversion_id}]...")
        
        # Set tracking variables for AST cleaning/simplification saves
        self._current_conversion_id = conversion_id
        self._current_output_dir = project_dir if project_dir else self.output_dir
        
        log_system_event(
            component="services.conversion",
            event_type="CONVERSION_PIPELINE_STARTED",
            message="Service pipeline invoked",
            metadata={
                "conversion_id": conversion_id,
                "script_path": script_path,
                "project_dir": project_dir,
                "visualize_ast": visualize_ast,
                "debug_structure": debug_structure,
                "use_modular": self.use_modular,
            },
        )
        
        # Use modular architecture if enabled
        if self.use_modular:
            return self._run_conversion_with_modules(
                cobol_script=cobol_script,
                script_path=script_path,
                conversion_id=conversion_id,
                project_dir=project_dir,
                output_path=output_path,
                project_name=Path(script_path).stem if script_path else "unknown",
                start_time=start_time
            )
        
        # Legacy path: Stage 1: Parse COBOL to AST (Deterministic)
        # Always parse fresh AST for each conversion_id - don't reuse old AST files
        # Update AST path to include conversion_id to ensure each run gets its own AST
        ast_path = Path(ast_json_path) if ast_json_path else None
        
        # Ensure AST path includes conversion_id to prevent reusing old AST files
        if ast_path and conversion_id and project_dir:
            # Check if conversion_id is already in the path
            if conversion_id not in str(ast_path):
                # Update path to include conversion_id: {project_dir}/{conversion_id}/{project_name}_ast.json
                conversion_dir = Path(project_dir) / conversion_id
                conversion_dir.mkdir(parents=True, exist_ok=True)
                ast_path = conversion_dir / ast_path.name
                self.logger.info(f"Updated AST path to include conversion_id: {ast_path}")
        
        # Always parse fresh AST - don't reuse old files
        # This ensures each conversion run uses the current COBOL code
        self.logger.info(f"Stage 1: Parsing COBOL code to AST [conversion_id={conversion_id}]...")
        parse_result = self.parser_service.parse_cobol_code(
            cobol_code=cobol_script,
            file_name=script_path,
            source_format="VARIABLE"  # Changed to VARIABLE - more flexible parsing
        )
            
        if not parse_result['success']:
            log_system_event(
                component="services.conversion",
                event_type="CONVERSION_PIPELINE_FAILED",
                message="Parser returned unsuccessful result",
                metadata={
                    "conversion_id": conversion_id,
                    "script_path": script_path,
                    "reason": parse_result.get('metadata', {}).get('error'),
                },
                level=logging.ERROR,
            )
            return {
                'success': False,
                'conversion_id': conversion_id,
                'error': 'Failed to parse COBOL code',
                'parse_error': parse_result.get('metadata', {}).get('error')
            }
        
        ast_json = parse_result['ast']
            
        # Save AST JSON with conversion_id in metadata
        # Always save to ensure we have the current conversion's AST
        if ast_path:
            Path(ast_path).parent.mkdir(parents=True, exist_ok=True)
            # Add conversion_id to AST metadata if it's a dict
            ast_with_metadata = ast_json
            if isinstance(ast_json, dict):
                ast_with_metadata = ast_json.copy()
                if 'metadata' not in ast_with_metadata:
                    ast_with_metadata['metadata'] = {}
                ast_with_metadata['metadata']['conversion_id'] = conversion_id
                ast_with_metadata['metadata']['stage'] = 1
                ast_with_metadata['metadata']['timestamp'] = datetime.now().isoformat()
            with open(ast_path, 'w', encoding='utf-8') as f:
                json.dump(ast_with_metadata, f, indent=2)
            self.logger.info(f"Saved AST to {ast_path}")
        
        # Analytics Stage 1: AST Analysis
        ast_analytics = self._run_analytics_stage(
            conversion_id=conversion_id,
            stage_name="ast_parsing",
            cobol_ast=ast_json,
            output_dir=ast_path.parent if ast_path else self.output_dir
        )
        
        # Also save to original ast_json_path if provided and different (for backward compatibility)
        if ast_json_path and str(ast_path) != str(ast_json_path):
            Path(ast_json_path).parent.mkdir(parents=True, exist_ok=True)
            with open(ast_json_path, 'w', encoding='utf-8') as f:
                json.dump(ast_with_metadata if 'ast_with_metadata' in locals() else ast_json, f, indent=2)
            self.logger.info(f"Also saved AST to {ast_json_path}")
        
        # Run AST to GAT pipeline (if AST path is available)
        # Use ast_path (with conversion_id) instead of ast_json_path
        if ast_path:
            try:
                # Extract project name from path
                project_name = Path(ast_path).stem.replace('_ast', '')
                gat_result = process_ast_to_gat(
                    ast_file_path=Path(ast_path),
                    project_name=project_name,
                    output_dir=Path(ast_path).parent,
                    epochs=200
                )
                if gat_result.get('success'):
                    self.logger.info(f"GAT pipeline completed for {project_name}")
                else:
                    self.logger.warning(f"GAT pipeline failed: {gat_result.get('error')}")
            except Exception as e:
                self.logger.error(f"Error running GAT pipeline: {e}", exc_info=True)
                # Don't fail the conversion if GAT fails
            
            # Stage 2: Build IR from AST (Deterministic)
            try:
                # Ensure we have ast_path
                if not ast_path:
                    ast_path = Path(ast_json_path) if ast_json_path else None
                
                if not ast_path:
                    self.logger.error("AST path not available for IR building")
                    raise ValueError("AST path is required for IR building")
                
                output_dir = ast_path.parent
                
                # Extract project name from path
                project_name = ast_path.stem.replace('_ast', '')
                
                # Check if IR files already exist (skip rebuild if they do)
                # Use same path construction as build_ir_from_ast: {output_dir}/{conversion_id}/{artifact_name}
                from utils.stage_execution import get_artifact_path
                ir_file_path = get_artifact_path(output_dir, conversion_id, "IR.json")
                dep_graph_path = get_artifact_path(output_dir, conversion_id, "dependency_graph.json")
                
                # Check if core IR files exist
                if ir_file_path.exists() and dep_graph_path.exists():
                    self.logger.info(f"Stage 2: IR files already exist, skipping rebuild [conversion_id={conversion_id}]...")
                    self.logger.info(f"  - IR.json: {ir_file_path} ({ir_file_path.stat().st_size} bytes)")
                    self.logger.info(f"  - dependency_graph.json: {dep_graph_path} ({dep_graph_path.stat().st_size} bytes)")
                    
                    # Return existing files as result
                    ir_result = {
                        'success': True,
                        'output_files': {
                            'ir_path': str(ir_file_path),
                            'dependency_graph_path': str(dep_graph_path)
                        },
                        'cached': True
                    }
                else:
                    self.logger.info(f"Stage 2: Building IR from AST [conversion_id={conversion_id}]...")
                    if not ir_file_path.exists():
                        self.logger.info(f"  - IR.json missing, will rebuild")
                    if not dep_graph_path.exists():
                        self.logger.info(f"  - dependency_graph.json missing, will rebuild")
                    # Use Variable Registry integrated IR conversion if enabled
                    if self.use_variable_registry:
                        self.logger.info(f"  - Using Variable Registry integrated IR conversion")
                        # Load AST for Variable Registry processing
                        with open(ast_path, 'r', encoding='utf-8') as f:
                            ast_json = json.load(f)
                        
                        # Convert using Variable Registry
                        registry_result = self.variable_registry_converter.convert_with_variable_registry(ast_json)
                        
                        # Save Variable Registry artifacts
                        registry_output_dir = output_dir / conversion_id
                        registry_output_dir.mkdir(parents=True, exist_ok=True)
                        
                        # Save Variable Registry data
                        registry_path = registry_output_dir / "variable_registry.json"
                        with open(registry_path, 'w', encoding='utf-8') as f:
                            json.dump({
                                "registry_summary": registry_result["variable_registry"].get_registry_summary(),
                                "java_classes": registry_result["java_classes"],
                                "method_constraints": registry_result["method_constraints"],
                                "conversion_metadata": registry_result["conversion_metadata"]
                            }, f, indent=2)
                        
                        self.logger.info(f"  - Variable Registry saved to: {registry_path}")
                        self.logger.info(f"  - Generated {len(registry_result['java_classes'])} Java classes")
                        self.logger.info(f"  - Generated {len(registry_result['method_constraints'])} method constraints")
                        
                        # Create ir_result compatible structure
                        ir_result = {
                            'success': True,
                            'output_files': {
                                'ir_path': str(registry_output_dir / "IR.json"),
                                'dependency_graph_path': str(registry_output_dir / "dependency_graph.json"),
                                'variable_registry_path': str(registry_path)
                            },
                            'enhanced_ir': registry_result["enhanced_ir"],
                            'dependency_graph': registry_result["dependency_graph"],
                            'variable_registry': registry_result["variable_registry"],
                            'method_constraints': registry_result["method_constraints"]
                        }
                        
                        # Save enhanced IR and dependency graph in standard format for compatibility
                        enhanced_ir = registry_result["enhanced_ir"]
                        dependency_graph = registry_result["dependency_graph"]
                        
                        # Save IR.json
                        ir_path = registry_output_dir / "IR.json"
                        with open(ir_path, 'w', encoding='utf-8') as f:
                            # Convert enhanced IR to standard format for compatibility
                            ir_data = {
                                "program_name": enhanced_ir.base_program.program_name,
                                "base_program": enhanced_ir.base_program.__dict__,
                                "uses_cics": enhanced_ir.uses_cics,
                                "uses_sql": enhanced_ir.uses_sql,
                                "uses_complex_redefines": enhanced_ir.uses_complex_redefines,
                                "enterprise_patterns": enhanced_ir.enterprise_patterns,
                                "metadata": enhanced_ir.metadata
                            }
                            json.dump(ir_data, f, indent=2, default=str)
                        
                        # Save dependency_graph.json
                        dep_graph_path = registry_output_dir / "dependency_graph.json"
                        with open(dep_graph_path, 'w', encoding='utf-8') as f:
                            json.dump(dependency_graph.__dict__, f, indent=2, default=str)
                        
                    else:
                        # Use standard IR conversion
                        ir_result = build_ir_from_ast(
                            conversion_id=conversion_id,
                            ast_file_path=ast_path,
                            project_name=project_name,
                            output_dir=output_dir
                        )
                if ir_result.get('success'):
                    self.logger.info(f"IR conversion completed for {project_name}")
                    
                    # Extract Variable Registry method constraints if available
                    method_constraints = ir_result.get('method_constraints', {})
                    if method_constraints:
                        self.logger.info(f"Variable Registry: {len(method_constraints)} method constraints available")
                    
                    # Analytics Stage 2: IR and Dependency Graph Analysis
                    ir_analytics = self._run_analytics_stage(
                        conversion_id=conversion_id,
                        stage_name="ir_conversion",
                        ir_data=ir_result.get('enhanced_ir'),
                        dependency_graph=ir_result.get('dependency_graph'),
                        variable_registry=ir_result.get('variable_registry'),
                        cobol_ast=ast_json,
                        output_dir=output_dir
                    )
                    
                    # Run program summarization workflow
                    try:
                        # Use paths from ir_result which include conversion_id subdirectory
                        output_files = ir_result.get('output_files', {})
                        ir_file_path = Path(output_files.get('ir_path', '')) if output_files.get('ir_path') else output_dir / "IR.json"
                        dep_graph_path = Path(output_files.get('dependency_graph_path', '')) if output_files.get('dependency_graph_path') else output_dir / "dependency_graph.json"
                        
                        if ir_file_path.exists() and dep_graph_path.exists():
                            # Stage 3: Summarize COBOL IR and Design Blueprint (LLM)
                            self.logger.info(f"Stage 3: Summarizing COBOL IR and designing blueprint [conversion_id={conversion_id}]...")
                            summary_result = summarize_cobol_program(
                                conversion_id=conversion_id,
                                ir_file_path=ir_file_path,
                                dependency_graph_file_path=dep_graph_path,
                                cobol_code=cobol_script,
                                output_dir=output_dir,  # Use cached Path
                                project_name=project_name,
                                generate_code=True  # Enable Java code generation
                            )
                            if summary_result.get('success'):
                                self.logger.info(f"Program summarization completed for {project_name}")
                                if summary_result.get('enhanced_graph_path'):
                                    self.logger.info(f"Enhanced dependency graph saved to: {summary_result.get('enhanced_graph_path')}")
                                
                                # Log Java code generation results
                                if summary_result.get('java_source_files'):
                                    saved_files = summary_result.get('saved_java_files', [])
                                    self.logger.info(f"Java code generation completed: {len(saved_files)} files generated")
                                    for file_path in saved_files[:5]:  # Log first 5 files
                                        self.logger.info(f"  - Generated: {file_path}")
                                    if len(saved_files) > 5:
                                        self.logger.info(f"  - ... and {len(saved_files) - 5} more files")
                                    
                                    # Analytics Stage 3: Java Code Analysis
                                    # Combine all generated Java code for analysis
                                    combined_java_code = ""
                                    for java_file in saved_files[:10]:  # Analyze first 10 files to avoid token limits
                                        try:
                                            with open(java_file, 'r', encoding='utf-8') as f:
                                                combined_java_code += f"\n// File: {java_file}\n" + f.read() + "\n"
                                        except Exception as e:
                                            self.logger.warning(f"Could not read Java file for analytics: {java_file}: {e}")
                                    
                                    java_analytics = self._run_analytics_stage(
                                        conversion_id=conversion_id,
                                        stage_name="java_generation",
                                        ir_data=ir_result.get('enhanced_ir'),
                                        dependency_graph=ir_result.get('dependency_graph'),
                                        variable_registry=ir_result.get('variable_registry'),
                                        cobol_ast=ast_json,
                                        java_code=combined_java_code,
                                        output_dir=output_dir
                                    )
                                    
                                    # Stage: Parse Java to IR (Deterministic)
                                    self.logger.info(f"Parsing Java code to IR [conversion_id={conversion_id}]...")
                                    try:
                                        from core.java_ir_conversion import parse_java_to_ir
                                        
                                        # Find Java files directory (under conversion_id workspace)
                                        if conversion_id:
                                            java_files_dir = output_dir / conversion_id / "src" / "main" / "java"
                                        else:
                                            java_files_dir = output_dir / "src" / "main" / "java"
                                        
                                        if java_files_dir.exists():
                                            java_ir_result = parse_java_to_ir(
                                                java_files_dir=java_files_dir,
                                                conversion_id=conversion_id,
                                                output_dir=output_dir
                                            )
                                            
                                            if java_ir_result.get('success'):
                                                self.logger.info(f"Java IR parsing completed: {java_ir_result.get('statistics', {})}")
                                                if java_ir_result.get('parse_errors'):
                                                    error_count = java_ir_result['parse_errors'].get('total_errors', 0)
                                                    self.logger.warning(f"Java IR parsing found {error_count} parse error(s)")
                                            else:
                                                # Java IR parsing failed - mark stage as failed
                                                error_msg = java_ir_result.get('error', 'Java IR parsing failed')
                                                self.logger.error(f"Java IR parsing failed: {error_msg}")
                                                log_system_event(
                                                    component="services.conversion",
                                                    event_type="JAVA_IR_PARSING_FAILED",
                                                    message="Java IR parsing failed",
                                                    metadata={
                                                        "conversion_id": conversion_id,
                                                        "error": error_msg,
                                                        "file_path": java_ir_result.get('file_path'),
                                                        "line_number": java_ir_result.get('line_number'),
                                                    },
                                                    level=logging.ERROR,
                                                )
                                                # Return failure - stage failed
                                                return {
                                                    'success': False,
                                                    'conversion_id': conversion_id,
                                                    'error': error_msg,
                                                    'stage': 'java_ir_parsing',
                                                    'parse_error': java_ir_result.get('parse_error'),
                                                }
                                        else:
                                            self.logger.warning(f"Java files directory not found: {java_files_dir}, skipping Java IR parsing")
                                    except Exception as e:
                                        self.logger.error(f"Java IR parsing error: {str(e)}", exc_info=True)
                                        # Return failure - stage failed
                                        return {
                                            'success': False,
                                            'conversion_id': conversion_id,
                                            'error': f"Java IR parsing error: {str(e)}",
                                            'stage': 'java_ir_parsing',
                                        }
                                        
                                        # Stage: Structural Filter Validation (Deterministic)
                                        self.logger.info(f"Running structural filter validation [conversion_id={conversion_id}]...")
                                        try:
                                            from core.java_structural_validation import validate_java_structure
                                            
                                            # Find Java files directory
                                            if conversion_id:
                                                java_files_dir = output_dir / conversion_id / "src" / "main" / "java"
                                            else:
                                                java_files_dir = output_dir / "src" / "main" / "java"
                                            
                                            # Load blueprint if available
                                            blueprint_path = output_dir / "blueprint.json"
                                            if not blueprint_path.exists():
                                                blueprint_path = None
                                            
                                            if java_files_dir.exists():
                                                filter_result = validate_java_structure(
                                                    java_files_dir=java_files_dir,
                                                    conversion_id=conversion_id,
                                                    blueprint_path=blueprint_path,
                                                    output_dir=output_dir
                                                )
                                                
                                                if filter_result.get('success'):
                                                    passed = filter_result.get('passed', False)
                                                    error_count = filter_result.get('error_count', 0)
                                                    warning_count = filter_result.get('warning_count', 0)
                                                    
                                                    self.logger.info(f"Structural filter validation completed: {error_count} errors, {warning_count} warnings")
                                                    
                                                    if not passed:
                                                        # Structural validation failed (has errors)
                                                        self.logger.warning(f"Structural validation found {error_count} error(s)")
                                                        # Don't fail pipeline - report issues but continue
                                                        # Stage 7 (review) can address these
                                                else:
                                                    # Filter validation itself failed
                                                    error_msg = filter_result.get('error', 'Structural validation failed')
                                                    self.logger.error(f"Structural validation failed: {error_msg}")
                                                    # Log but don't fail pipeline - filter errors are non-critical
                                            else:
                                                self.logger.warning(f"Java files directory not found: {java_files_dir}, skipping structural validation")
                                        except Exception as e:
                                            self.logger.error(f"Structural filter validation error: {str(e)}", exc_info=True)
                                            # Log but don't fail pipeline - filter errors are non-critical
                                        
                                        # Stage: IR Comparison (Deterministic)
                                        self.logger.info(f"Comparing COBOL IR vs Java IR [conversion_id={conversion_id}]...")
                                        try:
                                            from core.ir_comparison_validation import validate_ir_equivalence
                                            
                                            # Find IR files
                                            cobol_ir_path = output_dir / "IR.json"
                                            if conversion_id:
                                                java_ir_path = output_dir / f"{conversion_id}_java_ir.json"
                                            else:
                                                java_ir_path = output_dir / "java_ir.json"
                                            
                                            if cobol_ir_path.exists() and java_ir_path.exists():
                                                comparison_result = validate_ir_equivalence(
                                                    cobol_ir_path=cobol_ir_path,
                                                    java_ir_path=java_ir_path,
                                                    conversion_id=conversion_id,
                                                    output_dir=output_dir
                                                )
                                                
                                                if comparison_result.get('success'):
                                                    is_ok = comparison_result.get('is_ok', False)
                                                    critical_count = comparison_result.get('critical_count', 0)
                                                    major_count = comparison_result.get('major_count', 0)
                                                    
                                                    if is_ok:
                                                        self.logger.info(f"[OK] IR comparison passed: No critical or major differences")
                                                    else:
                                                        self.logger.warning(f"[WARN] IR comparison found {critical_count} critical, {major_count} major difference(s)")
                                                        self.logger.info(f"  Report: {comparison_result.get('report_path')}")
                                                else:
                                                    error_msg = comparison_result.get('error', 'IR comparison failed')
                                                    self.logger.error(f"IR comparison failed: {error_msg}")
                                                    # Log but don't fail pipeline - comparison errors are informational
                                            else:
                                                missing_files = []
                                                if not cobol_ir_path.exists():
                                                    missing_files.append(str(cobol_ir_path))
                                                if not java_ir_path.exists():
                                                    missing_files.append(str(java_ir_path))
                                                self.logger.warning(f"IR files not found: {', '.join(missing_files)}, skipping IR comparison")
                                        except Exception as e:
                                            self.logger.error(f"IR comparison error: {str(e)}", exc_info=True)
                                            # Log but don't fail pipeline - comparison errors are informational
                                        
                                        # Stage 7: IR-Based Code Review and Fix (LLM)
                                        self.logger.info(f"Running IR-based code review [conversion_id={conversion_id}]...")
                                        try:
                                            from core.ir_based_code_reviewer import review_and_fix_java_code
                                            from core.ir_based_review_validation import validate_patched_java_ir
                                            
                                            # Find Java files directory
                                            if conversion_id:
                                                java_files_dir = output_dir / conversion_id / "src" / "main" / "java"
                                            else:
                                                java_files_dir = output_dir / "src" / "main" / "java"
                                            
                                            # Find report files
                                            ir_comparison_diff_path = output_dir / "ir_comparison_diff.json"
                                            structural_filter_report_path = output_dir / "structural_filter_report.json"
                                            
                                            if (java_files_dir.exists() and 
                                                ir_comparison_diff_path.exists() and 
                                                structural_filter_report_path.exists()):
                                                
                                                # Create output directory for patched files
                                                patched_output_dir = output_dir / "patched_java"
                                                
                                                review_result = review_and_fix_java_code(
                                                    java_files_dir=java_files_dir,
                                                    ir_comparison_diff_path=ir_comparison_diff_path,
                                                    structural_filter_report_path=structural_filter_report_path,
                                                    conversion_id=conversion_id,
                                                    output_dir=patched_output_dir,
                                                    llm=None  # Will use default
                                                )
                                                
                                                if review_result.get('success'):
                                                    files_patched = review_result.get('files_patched', 0)
                                                    total_decisions = review_result.get('total_decisions', 0)
                                                    
                                                    if files_patched > 0:
                                                        self.logger.info(f"[OK] Code review completed: {files_patched} file(s) patched, {total_decisions} change(s)")
                                                        
                                                        # Validate patched files still parse to valid Java IR
                                                        patched_files = review_result.get('patched_files', {})
                                                        if patched_files:
                                                            validation_result = validate_patched_java_ir(
                                                                patched_java_files=patched_files,
                                                                conversion_id=conversion_id
                                                            )
                                                            
                                                            if validation_result.get('valid'):
                                                                self.logger.info(f"[OK] Patched files validated: {validation_result.get('classes_found', 0)} classes, {validation_result.get('methods_found', 0)} methods")
                                                            else:
                                                                self.logger.warning(f"[WARN] Patched files have parse errors: {validation_result.get('message')}")
                                                    else:
                                                        self.logger.info(f"Code review completed: No files needed patching")
                                                else:
                                                    error_msg = review_result.get('error', 'Code review failed')
                                                    self.logger.error(f"Code review failed: {error_msg}")
                                                    # Don't fail pipeline - review errors are non-critical
                                            else:
                                                missing_items = []
                                                if not java_files_dir.exists():
                                                    missing_items.append(f"Java files: {java_files_dir}")
                                                if not ir_comparison_diff_path.exists():
                                                    missing_items.append(f"IR comparison: {ir_comparison_diff_path}")
                                                if not structural_filter_report_path.exists():
                                                    missing_items.append(f"Structural filter: {structural_filter_report_path}")
                                                self.logger.warning(f"Missing items for code review: {', '.join(missing_items)}, skipping")
                                        except Exception as e:
                                            self.logger.error(f"Error running IR-based code review: {e}", exc_info=True)
                                            # Don't fail pipeline - review errors are non-critical
                                
                                # Check if blueprint was generated by workflow
                                blueprint_path = output_dir / "blueprint.json"  # Use cached Path
                                if blueprint_path.exists() and summary_result.get('blueprint_path'):
                                    self.logger.info(f"Blueprint already generated by workflow: {summary_result.get('blueprint_path')}")
                                else:
                                    # Fallback: Run Java design agent if blueprint wasn't generated by workflow
                                    self.logger.info(f"Blueprint not found, running Java design agent as fallback")
                                    try:
                                        summary_file_path = output_dir / f"{project_name}_program_summary.json"  # Use cached Path
                                        
                                        if summary_file_path.exists():
                                            self.logger.info(f"Starting Java blueprint design for {project_name}")
                                            design_result = design_java_blueprint(
                                                ir_file_path=ir_file_path,
                                                program_summary_file_path=summary_file_path,
                                                dependency_graph_file_path=dep_graph_path,
                                                output_dir=output_dir,  # Use cached Path
                                                project_name=project_name
                                            )
                                            if design_result.get('success'):
                                                self.logger.info(f"Java blueprint design completed for {project_name}")
                                                self.logger.info(f"Blueprint saved to: {design_result.get('blueprint_path')}")
                                            else:
                                                error_msg = design_result.get('error', 'Unknown error')
                                                self.logger.warning(f"Java blueprint design failed: {error_msg}")
                                        else:
                                            self.logger.warning(f"Program summary file not found: {summary_file_path}, cannot run Java design")
                                    except Exception as e:
                                        self.logger.error(f"Error running Java design agent: {e}", exc_info=True)
                                        # Don't fail the conversion if design fails
                            else:
                                self.logger.warning(f"Program summarization failed: {summary_result.get('error')}")
                        else:
                            self.logger.warning(f"IR or dependency graph files not found, skipping summarization")
                    except Exception as e:
                        self.logger.error(f"Error running program summarization: {e}", exc_info=True)
                        # Don't fail the conversion if summarization fails
                else:
                    # IR build failed - stop pipeline
                    build_error = ir_result.get('error', 'IR build failed')
                    
                    self.logger.error(f"IR build failed: {build_error}")
                    log_system_event(
                        component="services.conversion",
                        event_type="IR_BUILD_FAILED",
                        message="IR build failed, stopping pipeline before LLM stages",
                        metadata={
                            "conversion_id": conversion_id,
                            "error": build_error,
                        },
                        level=logging.ERROR,
                    )
                    # Return early - don't proceed to LLM stages
                    return {
                        'success': False,
                        'conversion_id': conversion_id,
                        'error': build_error,
                        'stage': 'ir_build',
                    }
            except Exception as e:
                self.logger.error(f"Error running IR conversion: {e}", exc_info=True)
                # Don't fail the conversion if IR conversion fails (but log it)
        
        # Check if Java code was already generated by Stage 3 (modular pipeline)
        java_files_generated_by_stage3 = False
        try:
            if 'summary_result' in locals() and summary_result.get('java_source_files'):
                java_files_generated_by_stage3 = True
                saved_files = summary_result.get('saved_java_files', [])
                self.logger.info(f"✓ Java code already generated by Stage 3 (modular pipeline with IR/summary/dependency_graph context)")
                self.logger.info(f"✓ Generated {len(saved_files)} Java files using JavaCodeGenerator with full context")
                self.logger.info(f"✓ Skipping old AST-based conversion (Step 8) to avoid overwriting good code")
        except:
            pass
        
        # Also check if modular architecture output exists (in case called from external code)
        if not java_files_generated_by_stage3 and conversion_id and project_dir:
            modular_java_dir = Path(project_dir) / conversion_id / "generation" / conversion_id / "java_code" / "src" / "main" / "java"
            if modular_java_dir.exists():
                java_files = list(modular_java_dir.rglob("*.java"))
                if java_files:
                    java_files_generated_by_stage3 = True
                    self.logger.info(f"✓ Found {len(java_files)} Java files from modular architecture output")
                    self.logger.info(f"✓ Skipping old AST-based conversion (modular output detected)")
        
        # Stage 5: Extract Blocks and Structure Code (Deterministic)
        # Only needed if Stage 3 didn't generate Java code (fallback path)
        if not java_files_generated_by_stage3:
            self.logger.info(f"Stage 5: Extracting top-level blocks [conversion_id={conversion_id}]...")
        else:
            self.logger.info(f"Stage 5: Skipping block extraction (Java code already generated by Stage 3)")
            self.logger.info(f"Stage 5: Using modular pipeline output instead of block-based conversion")
        
        top_level_blocks = extract_top_level_blocks_cobol(ast_json) if not java_files_generated_by_stage3 else []
        
        if not top_level_blocks and not java_files_generated_by_stage3:
            # Only error if BOTH Stage 3 didn't run AND block extraction failed
            log_system_event(
                component="services.conversion",
                event_type="CONVERSION_PIPELINE_FAILED",
                message="No top-level blocks identified in AST (fallback path failed)",
                metadata={
                    "conversion_id": conversion_id,
                    "script_path": script_path,
                    "ast_size": len(json.dumps(ast_json)) if ast_json else 0,
                },
                level=logging.ERROR,
            )
            return {
                'success': False,
                'conversion_id': conversion_id,
                'error': 'No top-level blocks found in COBOL code'
            }
        elif not top_level_blocks and java_files_generated_by_stage3:
            # Stage 3 succeeded, so no blocks is expected behavior
            self.logger.info(f"Stage 5: No blocks extracted (not needed - Stage 3 already generated Java)")
        
        # Save blocks JSON with conversion_id
        if blocks_json_path:
            Path(blocks_json_path).parent.mkdir(parents=True, exist_ok=True)
            blocks_with_metadata = {
                'conversion_id': conversion_id,
                'stage': 5,
                'timestamp': datetime.now().isoformat(),
                'blocks': top_level_blocks
            }
            with open(blocks_json_path, 'w', encoding='utf-8') as f:
                json.dump(blocks_with_metadata, f, indent=2)
        
        # Script-level analysis (part of Stage 5)
        self.logger.info(f"Stage 5: Analyzing script structure [conversion_id={conversion_id}]...")
        script_analysis = self.script_analysis_service.analyze_script(top_level_blocks)
        
        # Build context (part of Stage 5)
        self.logger.info(f"Stage 5: Building context from AST [conversion_id={conversion_id}]...")
        context_blocks = build_context_from_cobol_ast(ast_json)
        
        # Extract global context (part of Stage 5)
        global_context = extract_global_context_cobol(ast_json, script_analysis)
        global_context_formatted = format_global_context_for_llm(global_context)
        
        # Load idioms mapping (part of Stage 5)
        if idioms_path is None:
            idioms_path = get_config('paths.defaults.cobol_idioms_mapping', 'utils/cobol_java_mapping.json')
        
        idioms_map = {}
        idioms_path_obj = Path(idioms_path)
        if idioms_path_obj.exists():
            with open(idioms_path_obj, 'r', encoding='utf-8') as f:
                idioms_map = json.load(f)
        
        # Block-level analysis (part of Stage 5)
        self.logger.info(f"Stage 5: Analyzing blocks semantically [conversion_id={conversion_id}]...")
        block_analyses = self.block_analysis_service.analyze_conversion_blocks(
            context_blocks=context_blocks,
            cobol_code=cobol_script,
            target_blocks=top_level_blocks
        )
        
        # Extract setup statements and batch them (part of Stage 5)
        self.logger.info(f"Stage 5: Extracting setup statements [conversion_id={conversion_id}]...")
        setup_blocks, remaining_blocks = self.extract_setup_statements_cobol(top_level_blocks)
        
        java_code_blocks = []
        
        # Step 8a: Process setup statements in batch (if any)
        if setup_blocks:
            self.logger.info(f"Step 8a: Processing {len(setup_blocks)} setup statements in batch...")
            setup_code = self.process_setup_statements_batch(
                setup_blocks=setup_blocks,
                global_context=global_context_formatted,
                idioms_map=idioms_map,
                llm=self.llm_client,
                debug_dir=debug_dir or "."
            )
            java_code_blocks.append(f"// === GLOBAL SETUP STATEMENTS ===\n{setup_code}\n")
        
        # Step 8b: Convert remaining blocks to Java (ONLY if Stage 3 didn't generate Java code)
        if java_files_generated_by_stage3:
            self.logger.info(f"Step 8: Skipping old AST-based conversion - Java code already generated by Stage 3 with full context")
            self.logger.info(f"Step 8: Using modular pipeline output (IR + summary + dependency_graph)")
            
            # Create a symbolic combined file for backward compatibility
            # This ensures the API endpoint can find an output file
            if output_path and 'summary_result' in locals():
                try:
                    saved_files = summary_result.get('saved_java_files', [])
                    if saved_files:
                        # Find the main application class (usually ends with Application.java)
                        main_file = None
                        for file_path in saved_files:
                            if 'Application.java' in file_path:
                                main_file = file_path
                                break
                        
                        if not main_file:
                            main_file = saved_files[0]  # Use first file as fallback
                        
                        # Create combined file pointing to modular structure
                        combined_content = f"""// This is a combined reference file for backward compatibility
// The actual Java code is generated in Spring Boot modular structure
// See: {Path(main_file).parent}

// Main application class: {Path(main_file).name}
// Total files generated: {len(saved_files)}

// To run the application, navigate to the src/main/java directory
// and run: mvn spring-boot:run

// Generated files:
{chr(10).join(f'//   - {Path(f).name}' for f in saved_files[:10])}
{f'//   ... and {len(saved_files) - 10} more files' if len(saved_files) > 10 else ''}
"""
                        combined_path = Path(output_path)
                        combined_path.parent.mkdir(parents=True, exist_ok=True)
                        with open(combined_path, 'w', encoding='utf-8') as f:
                            f.write(combined_content)
                        self.logger.info(f"Created combined reference file for backward compatibility: {combined_path}")
                except Exception as e:
                    self.logger.warning(f"Could not create combined reference file: {e}")
            
            # Skip block conversion
            java_code_blocks = []
        else:
            self.logger.info(f"Step 8b: Converting {len(remaining_blocks)} blocks to Java (fallback - Stage 3 did not generate code)...")
        
        for i, block in enumerate(remaining_blocks, 1) if not java_files_generated_by_stage3 else []:
            block_number = str(block.get('block_id', i))
            block_analysis = block_analyses.get(block_number, '')
            
            # Check token count for decomposition decision
            test_prompt = f"Convert COBOL AST: {json.dumps(block.get('body', {}), indent=2)} with analysis: {block_analysis}"
            token_count = self.count_tokens(test_prompt)
            
            self.logger.info(f"Block {i}: Estimated tokens: {token_count:,}")
            
            # Decompose if exceeds token limit (use lower threshold for rate limits)
            threshold = min(get_config('thresholds.tokens.block_token_threshold', 40000), 25000)
            if token_count > threshold:
                self.logger.info(f"Block {i}: Token count exceeds threshold, decomposing...")
                java_code = self.process_large_block_with_on_demand_summaries(
                    block=block,
                    parent_number=block_number,
                    context_blocks=context_blocks,
                    cobol_code=cobol_script,
                    global_context=global_context_formatted,
                    idioms_map=idioms_map,
                    llm=self.llm_client,
                    block_idx=i,
                    max_depth=2,
                    debug_dir=debug_dir or ".",
                    method_constraints=method_constraints if 'method_constraints' in locals() else None
                )
            else:
                self.logger.info(f"Block {i}: Token count within limits, processing normally...")
                java_code = self.process_single_block(
                    block=block,
                    block_analysis=block_analysis,
                    global_context=global_context_formatted,
                    idioms_map=idioms_map,
                    llm=self.llm_client,
                    block_idx=i,
                    debug_dir=debug_dir or ".",
                    method_constraints=method_constraints if 'method_constraints' in locals() else None
                )
            
            java_code_blocks.append(java_code)
        
        # Stage 5 (continued): Generate modular Java classes (ONLY if old conversion path ran)
        if java_files_generated_by_stage3:
            self.logger.info(f"Stage 5: Skipping modular class generation - already done by Stage 3")
            # Use empty structure for backward compatibility
            package_structure = {'classes': [], 'files': []}
            combined_java_code = ""
        else:
            self.logger.info(f"Stage 5: Generating modular Java classes [conversion_id={conversion_id}]...")
            
            # Combine all blocks first
            combined_java_code = '\n\n'.join(java_code_blocks)
            
            # Chunk into modular classes
            chunks = chunk_java_code(combined_java_code, chunk=True)
            
            # Create package structure
            package_name = get_config('java.package.name', 'com.company.cobol')
            package_structure = create_java_package_structure(chunks, package_name)
        
        # Step 10: Save modular output (ONLY if old conversion path ran)
        if output_path and not java_files_generated_by_stage3:
            output_dir = Path(output_path).parent
            output_dir.mkdir(parents=True, exist_ok=True)
            
            # Save each class as separate file
            for file_info in package_structure['files']:
                file_path = output_dir / file_info['path']
                file_path.parent.mkdir(parents=True, exist_ok=True)
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(file_info['content'])
                self.logger.info(f"Saved Java class: {file_path}")
            
            # Also save combined version for backward compatibility
            combined_path = output_dir / Path(output_path).name
            with open(combined_path, 'w', encoding='utf-8') as f:
                f.write(combined_java_code)
            self.logger.info(f"Saved combined Java file: {combined_path}")
            self.logger.info(f"Combined file size: {len(combined_java_code)} characters")
            
            # Verify file was saved
            if combined_path.exists():
                self.logger.info(f"[OK] Verified combined file exists: {combined_path}")
            else:
                self.logger.error(f"[FAIL] Combined file was not saved: {combined_path}")
            
            final_java_code = combined_java_code
        elif java_files_generated_by_stage3:
            # Stage 3 generated files - no combined code needed
            final_java_code = "// See {conversion_id}/src/main/java/ for generated Spring Boot files"
        else:
            # No files generated (shouldn't happen, but safe fallback)
            final_java_code = combined_java_code if 'combined_java_code' in locals() else ""
        
        processing_time = time.time() - start_time
        self.logger.info(f"Conversion completed in {processing_time:.2f}s")
        log_system_event(
            component="services.conversion",
            event_type="CONVERSION_PIPELINE_COMPLETED",
            message="Service pipeline completed successfully",
            metadata={
                "conversion_id": conversion_id,
                "script_path": script_path,
                "processing_time": round(processing_time, 4),
                "output_path": output_path,
                "blocks_converted": len(java_code_blocks),
            },
        )
        
        # Analytics Stage 4: Final Pipeline Analysis
        final_analytics = None
        if self.analytics_enabled:
            # Collect all available data for final comprehensive analysis
            final_ir_data = ir_result.get('enhanced_ir') if 'ir_result' in locals() and ir_result else None
            final_dependency_graph = ir_result.get('dependency_graph') if 'ir_result' in locals() and ir_result else None
            final_variable_registry = ir_result.get('variable_registry') if 'ir_result' in locals() and ir_result else None
            
            final_analytics = self._run_analytics_stage(
                conversion_id=conversion_id,
                stage_name="pipeline_complete",
                ir_data=final_ir_data,
                dependency_graph=final_dependency_graph,
                variable_registry=final_variable_registry,
                cobol_ast=ast_json if 'ast_json' in locals() else None,
                java_code=final_java_code if not java_files_generated_by_stage3 else None,
                output_dir=self.output_dir
            )
        
        # Ensure JSON serializability by converting Path objects to strings
        result = {
            'success': True,
            'conversion_id': conversion_id,
            'java_code': final_java_code if not java_files_generated_by_stage3 else "// See {conversion_id}/src/main/java/ for generated Spring Boot files",
            'output_path': str(output_path) if output_path else None,
            'processing_time': round(processing_time, 4),
            'blocks_converted': len(java_code_blocks) if not java_files_generated_by_stage3 else 0,
            'ast_json_path': str(ast_json_path) if ast_json_path else None,
            'blocks_json_path': str(blocks_json_path) if blocks_json_path else None,
            'pipeline': 'modular' if java_files_generated_by_stage3 else 'ast-based',
            'analytics_enabled': self.analytics_enabled,
            'analytics_depth': self.analytics_depth,
            'analytics_results': final_analytics.__dict__ if final_analytics else None,
        }
        
        # Add package structure info only if old conversion path ran
        if not java_files_generated_by_stage3:
            result['modular_classes'] = len(package_structure.get('classes', []))
            result['package_files'] = [
                {
                    'name': cls['name'],
                    'file_path': cls['file_path']
                } for cls in package_structure.get('classes', [])
            ]
            result['package_name'] = package_structure.get('package_name', '')
        else:
            # Add Stage 3 results if available
            if 'summary_result' in locals():
                result['java_files'] = summary_result.get('saved_java_files', [])
                result['blueprint_path'] = summary_result.get('blueprint_path')
                result['summary_path'] = summary_result.get('summary_path')
                self.logger.info(f"✓ Using modular pipeline with full context (IR + summary + dependency_graph)")
                self.logger.info(f"✓ Generated {len(result.get('java_files', []))} Spring Boot files")
        
        return result
    
    def _run_conversion_with_modules(
        self,
        cobol_script: str,
        script_path: str,
        conversion_id: str,
        project_dir: str,
        output_path: Optional[str],
        project_name: str,
        start_time: float
    ) -> Dict[str, Any]:
        """
        Run conversion using modular architecture (AnalysisModule + GenerationModule).
        
        This method uses the modular architecture for cleaner separation of concerns
        and organized output paths.
        """
        from pathlib import Path
        
        output_dir = Path(project_dir) if project_dir else self.output_dir
        project_name = project_name or Path(script_path).stem if script_path else "unknown"
        
        try:
            # Stage 1-3: Analysis Module (Parse → IR → Summary)
            self.logger.info(f"[Modular] Running Analysis Module [conversion_id={conversion_id}]...")
            analysis_result = self.analysis_module.analyze_cobol(
                cobol_code=cobol_script,
                file_name=script_path,
                conversion_id=conversion_id,
                output_dir=output_dir,
                project_name=project_name
            )
            
            if not analysis_result.get('success'):
                errors = analysis_result.get('errors', [])
                self.logger.error(f"Analysis module failed: {errors}")
                return {
                    'success': False,
                    'conversion_id': conversion_id,
                    'error': f"Analysis failed: {', '.join(errors)}",
                    'pipeline': 'modular',
                    'stage': 'analysis'
                }
            
            # Extract paths from analysis result
            output_files = analysis_result.get('output_files', {})
            ir_path = Path(output_files.get('ir_path'))
            dependency_graph_path = Path(output_files.get('dependency_graph_path'))
            pruned_dependency_graph_path = output_files.get('dependency_graph_pruned_path')
            dependency_graph_for_generation = dependency_graph_path
            if pruned_dependency_graph_path:
                pruned_path = Path(pruned_dependency_graph_path)
                if pruned_path.exists():
                    dependency_graph_for_generation = pruned_path
                    self.logger.info(f"[Modular] Using pruned dependency graph: {pruned_path}")
                else:
                    self.logger.warning(f"[Modular] Pruned dependency graph missing at {pruned_path}, falling back to full graph")
            program_summary_path = Path(output_files.get('program_summary_path'))
            ast_path = Path(output_files.get('ast_path'))
            
            self.logger.info(f"[Modular] Analysis completed successfully")
            self.logger.info(f"  - AST: {ast_path}")
            self.logger.info(f"  - IR: {ir_path}")
            self.logger.info(f"  - Dependency Graph (full): {dependency_graph_path}")
            if dependency_graph_for_generation != dependency_graph_path:
                self.logger.info(f"  - Dependency Graph (pruned): {dependency_graph_for_generation}")
            self.logger.info(f"  - Summary: {program_summary_path}")
            
            # Stage 4-7: Generation Module (Blueprint → Code → Validation → Review)
            self.logger.info(f"[Modular] Running Generation Module [conversion_id={conversion_id}]...")
            generation_result = self.generation_module.generate_java_code(
                ir_path=ir_path,
                dependency_graph_path=dependency_graph_for_generation,
                program_summary_path=program_summary_path,
                conversion_id=conversion_id,
                output_dir=output_dir,
                project_name=project_name
            )
            
            if not generation_result.get('success'):
                errors = generation_result.get('errors', [])
                warnings = generation_result.get('warnings', [])
                self.logger.warning(f"Generation module completed with issues: {errors}")
                # Don't fail completely - return partial results
                return {
                    'success': True,  # Partial success
                    'conversion_id': conversion_id,
                    'pipeline': 'modular',
                    'analysis_result': analysis_result,
                    'generation_result': generation_result,
                    'warnings': warnings,
                    'errors': errors
                }
            
            # Extract generation output files
            gen_output_files = generation_result.get('output_files', {})
            java_code_dir = gen_output_files.get('java_code_dir')
            blueprint_path = gen_output_files.get('blueprint_path')
            java_files = generation_result.get('java_files', [])
            
            self.logger.info(f"[Modular] Generation completed successfully")
            self.logger.info(f"  - Blueprint: {blueprint_path}")
            self.logger.info(f"  - Java Code: {java_code_dir}")
            self.logger.info(f"  - Generated {len(java_files)} Java files")
            
            # Analytics for Modular Pipeline
            modular_analytics = None
            if self.analytics_enabled:
                # Collect data from modular pipeline results
                modular_ir_data = analysis_result.get('ir_data')
                modular_dependency_graph = analysis_result.get('dependency_graph')
                modular_variable_registry = analysis_result.get('variable_registry')
                
                # Combine Java code from generated files for analysis
                combined_java_code = ""
                for java_file in java_files[:5]:  # Analyze first 5 files
                    try:
                        with open(java_file, 'r', encoding='utf-8') as f:
                            combined_java_code += f"\n// File: {java_file}\n" + f.read() + "\n"
                    except Exception as e:
                        self.logger.warning(f"Could not read Java file for analytics: {java_file}: {e}")
                
                modular_analytics = self._run_analytics_stage(
                    conversion_id=conversion_id,
                    stage_name="modular_pipeline_complete",
                    ir_data=modular_ir_data,
                    dependency_graph=modular_dependency_graph,
                    variable_registry=modular_variable_registry,
                    java_code=combined_java_code,
                    output_dir=Path(output_path).parent if output_path else self.output_dir
                )
            
            # Prepare result
            processing_time = time.time() - start_time
            result = {
                'success': True,
                'conversion_id': conversion_id,
                'pipeline': 'modular',
                'processing_time': round(processing_time, 4),
                'output_path': str(java_code_dir) if java_code_dir else str(output_path),
                'ast_json_path': str(ast_path),
                'java_files': java_files,
                'blueprint_path': blueprint_path,
                'ir_path': str(ir_path),
                'dependency_graph_path': str(dependency_graph_path),
                'program_summary_path': str(program_summary_path),
                'analysis_result': analysis_result,
                'generation_result': generation_result,
                'analytics_enabled': self.analytics_enabled,
                'analytics_depth': self.analytics_depth,
                'analytics_results': modular_analytics.__dict__ if modular_analytics else None,
            }
            
            log_system_event(
                component="services.conversion",
                event_type="CONVERSION_PIPELINE_COMPLETED",
                message="Modular pipeline completed successfully",
                metadata={
                    "conversion_id": conversion_id,
                    "processing_time": round(processing_time, 4),
                    "pipeline": "modular",
                    "java_files_count": len(java_files),
                },
            )
            
            return result
            
        except Exception as e:
            self.logger.error(f"Error in modular conversion pipeline: {e}", exc_info=True)
            log_system_event(
                component="services.conversion",
                event_type="CONVERSION_PIPELINE_FAILED",
                message="Modular pipeline failed",
                metadata={
                    "conversion_id": conversion_id,
                    "error": str(e),
                    "pipeline": "modular",
                },
                level=logging.ERROR,
            )
            return {
                'success': False,
                'conversion_id': conversion_id,
                'error': f"Modular pipeline error: {str(e)}",
                'pipeline': 'modular'
            }

