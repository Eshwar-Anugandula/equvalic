"""
COBOL Parser Service - Wraps Tree-sitter COBOL parser and provides Python interface

NOTE: This service is now wrapped by the parser factory system.
For new code, use: parsers.ParserFactory.get_parser() instead of directly using this service.
This service is kept for backward compatibility and is used by TreeSitterParserWrapper.
"""
import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional
import sys
from pathlib import Path as PathLib

# Import cobol_preprocessor from parsers directory
preprocessor_path = PathLib(__file__).parent.parent / "parsers" / "Antler-proleap_parser" / "tools"
if str(preprocessor_path) not in sys.path:
    sys.path.insert(0, str(preprocessor_path))
from cobol_preprocessor import CobolPreprocessor
from utils.system_logging import SystemLogger

# Import AST transformations
try:
    parser_dir = Path(__file__).parent.parent / "parsers" / "tree_sitter_cobol"
    if str(parser_dir) not in sys.path:
        sys.path.insert(0, str(parser_dir))
    from transform_ast import transform_if_blocks_from_ast_dict
    from transform_data_division import transform_data_division_from_ast_dict
    IF_TRANSFORMATION_AVAILABLE = True
    DATA_DIVISION_TRANSFORMATION_AVAILABLE = True
except ImportError as e:
    IF_TRANSFORMATION_AVAILABLE = False
    DATA_DIVISION_TRANSFORMATION_AVAILABLE = False

logger = SystemLogger("services.cobol_parser_service")


class CobolParserService:
    """Service for parsing COBOL code using Tree-sitter COBOL parser"""

    def __init__(self, docker_image: str = "tree-sitter-cobol-parser"):
        """
        Initialize COBOL parser service
        
        Args:
            docker_image: Docker image name for Tree-sitter COBOL parser
        """
        self.docker_image = docker_image
        self.logger = logger
        # Initialize preprocessor with dynamic copybook path discovery
        # The preprocessor will automatically discover copybook paths based on project structure
        self._preprocessor = CobolPreprocessor()
    
    def _check_docker_available(self) -> Dict[str, Any]:
        """Check if Docker is available and the image exists"""
        try:
            # Check if docker command exists
            result = subprocess.run(
                ["docker", "--version"],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode != 0:
                return {"available": False, "error": "Docker command failed"}
            
            # Check if the image exists
            result = subprocess.run(
                ["docker", "images", "-q", self.docker_image],
                capture_output=True,
                text=True,
                timeout=5
            )
            image_exists = bool(result.stdout.strip())
            
            return {
                "available": True,
                "image_exists": image_exists,
                "error": None if image_exists else f"Docker image '{self.docker_image}' not found"
            }
        except FileNotFoundError:
            return {"available": False, "error": "Docker command not found in PATH"}
        except subprocess.TimeoutExpired:
            return {"available": False, "error": "Docker command timed out"}
        except Exception as e:
            return {"available": False, "error": f"Error checking Docker: {str(e)}"}

    def parse_cobol_file(
        self,
        cobol_file_path: str,
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL file using Tree-sitter COBOL parser via Docker
        
        Args:
            cobol_file_path: Path to COBOL source file
            source_format: COBOL source format (FIXED, VARIABLE, TANDEM)
                          Default is VARIABLE
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        self.logger.info(f"[CobolParserService v2.0-STDOUT] Parsing: {cobol_file_path}")
        
        cobol_path = Path(cobol_file_path)
        if not cobol_path.exists():
            raise FileNotFoundError(f"COBOL file not found: {cobol_file_path}")
        
        # Normalize COBOL code using preprocessor based on format
        normalize_code = (source_format in ["FIXED", "VARIABLE"])
        
        if normalize_code:
            with open(cobol_path, 'r', encoding='utf-8') as f:
                original_code = f.read()
            
            # Use preprocessor for basic normalization
            if source_format == "VARIABLE":
                # Use preprocessor to expand COPY statements and normalize
                normalized_code = self._preprocessor.preprocess(original_code, str(cobol_path))
            else:  # FIXED format
                # Use preprocessor for basic normalization, then apply FIXED-specific fixes
                normalized_code = self._preprocessor.preprocess(original_code, str(cobol_path))
                # Apply FIXED format specific normalization (column 7 comments, quotes)
                normalized_code = self._normalize_cobol_for_fixed_format(normalized_code)
            
            # Write normalized version to a temp file
            with tempfile.NamedTemporaryFile(mode='w', suffix='.cob', delete=False, encoding='utf-8') as temp_file:
                temp_file.write(normalized_code)
                temp_cobol_path = temp_file.name
            
            # Update cobol_path to use normalized version
            cobol_path = Path(temp_cobol_path)
            cleanup_temp = True
        else:
            cleanup_temp = False

        # Create temporary output file if not provided
        if output_path is None:
            temp_file = tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False)
            output_path = temp_file.name
            temp_file.close()

        output_path_obj = Path(output_path)
        output_path_obj.parent.mkdir(parents=True, exist_ok=True)

        # Get absolute paths for Docker volume mount
        cobol_abs = cobol_path.resolve()
        output_abs = output_path_obj.resolve()
        workspace_dir = cobol_abs.parent
        
        # Ensure output directory exists
        output_path_obj.parent.mkdir(parents=True, exist_ok=True)

        # Build Docker command for Tree-sitter parser
        # The parser writes to stdout by default, we'll capture it
        cmd = [
            "docker", "run", "--rm",
            "-v", f"{workspace_dir}:/workspace",
            self.docker_image,
            f"/workspace/{cobol_abs.name}"
        ]

        try:
            self.logger.info(f"Parsing COBOL file: {cobol_file_path}")
            
            # Log Docker operation
            from utils.system_logging import log_system_event
            from utils.detailed_trace_logging import add_file_to_details
            
            log_system_event(
                component="services.parser",
                event_type="DOCKER_PARSE_STARTED",
                message="Docker COBOL parser invoked",
                metadata={
                    "cobol_file": str(cobol_path),
                    "output_file": str(output_path_obj),
                    "source_format": source_format,
                    "docker_image": self.docker_image,
                    "docker_cmd": " ".join(cmd),
                },
                file_details=[
                    add_file_to_details(str(cobol_path), role="cobol_source", include_content=True),
                ],
            )
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=True
            )
            
            self.logger.info(f"Docker command completed")
            self.logger.info(f"Return code: {result.returncode}")
            
            # Parser writes JSON to stdout, parse it
            if result.stdout:
                try:
                    parser_result = json.loads(result.stdout)
                    self.logger.info(f"Parsed JSON from stdout successfully")
                    
                    # Write the result to the output file
                    with open(output_path_obj, 'w', encoding='utf-8') as f:
                        json.dump(parser_result, f, indent=2)
                    self.logger.info(f"Wrote AST to: {output_path_obj}")
                    
                except json.JSONDecodeError as e:
                    self.logger.error(f"Failed to parse JSON from stdout: {e}")
                    self.logger.error(f"STDOUT: {result.stdout[:1000]}")
                    raise RuntimeError(f"Failed to parse JSON output from parser: {e}")
            else:
                self.logger.error(f"No stdout from Docker command")
                self.logger.error(f"STDERR: {result.stderr}")
                raise RuntimeError("Parser produced no output")

            # Read the generated AST JSON
            if output_path_obj.exists():
                self.logger.info(f"AST file exists: {output_path_obj}")
                with open(output_path_obj, 'r', encoding='utf-8') as f:
                    parser_result = json.load(f)
                
                # Tree-sitter returns {success, ast, metadata} structure
                # Extract AST from the result
                ast_json = parser_result.get("ast") if isinstance(parser_result, dict) and "ast" in parser_result else parser_result
                success = parser_result.get("success", True) if isinstance(parser_result, dict) else True
                
                # SAVE ORIGINAL AST (before any transformations)
                original_ast_path = output_path_obj.parent / f"{output_path_obj.stem}_original.json"
                try:
                    with open(original_ast_path, 'w', encoding='utf-8') as f:
                        json.dump(ast_json, f, indent=2)
                    self.logger.info(f"✅ Saved ORIGINAL AST (raw from Docker): {original_ast_path}")
                except Exception as e:
                    self.logger.error(f"❌ Failed to save original AST: {e}", exc_info=True)
                
                # Log successful parse
                log_system_event(
                    component="services.parser",
                    event_type="DOCKER_PARSE_COMPLETED",
                    message="Docker COBOL parser completed successfully",
                    metadata={
                        "cobol_file": str(cobol_path),
                        "ast_file": str(output_path_obj),
                        "original_ast_file": str(original_ast_path),
                        "ast_size_bytes": output_path_obj.stat().st_size,
                        "parser": parser_result.get("metadata", {}).get("parser", "tree-sitter-cobol") if isinstance(parser_result, dict) else "tree-sitter-cobol",
                        "docker_stdout": result.stdout[:500] if result.stdout else None,
                        "docker_stderr": result.stderr[:500] if result.stderr else None,
                    },
                    file_details=[
                        add_file_to_details(str(output_path_obj), role="ast_json", include_content=False, max_size=50000),  # AST can be huge
                    ],
                )

                # Apply AST transformations if available
                if_blocks_transformed = 0
                data_entries_nested = 0
                
                if IF_TRANSFORMATION_AVAILABLE and isinstance(ast_json, dict):
                    try:
                        self.logger.info("Applying IF block transformation to AST...")
                        transformed_ast = transform_if_blocks_from_ast_dict(ast_json)
                        
                        # Count IF blocks transformed
                        def count_if_statements(node, count=0):
                            if isinstance(node, dict):
                                if node.get("type") == "ifStatement":
                                    count += 1
                                for child in node.get("children", []):
                                    count = count_if_statements(child, count)
                            return count
                        
                        if_blocks_transformed = count_if_statements(transformed_ast)
                        ast_json = transformed_ast
                        self.logger.info(f"IF block transformation completed: {if_blocks_transformed} IF blocks nested")
                    except Exception as transform_error:
                        self.logger.warning(f"IF block transformation failed: {transform_error}. Using flat AST.")
                
                # Apply Data Division nesting transformation
                if DATA_DIVISION_TRANSFORMATION_AVAILABLE and isinstance(ast_json, dict):
                    try:
                        self.logger.info("Applying Data Division nesting transformation...")
                        transformed_ast = transform_data_division_from_ast_dict(ast_json)
                        
                        # Count nested data entries (entries with children)
                        def count_nested_data_entries(node, count=0):
                            if isinstance(node, dict):
                                node_type = node.get("type", "").lower()
                                if any(keyword in node_type for keyword in ["datadescription", "data_description"]):
                                    if node.get("children"):
                                        count += 1
                                for child in node.get("children", []):
                                    count = count_nested_data_entries(child, count)
                            return count
                        
                        data_entries_nested = count_nested_data_entries(transformed_ast)
                        ast_json = transformed_ast
                        self.logger.info(f"Data Division transformation completed: {data_entries_nested} data entries nested")
                    except Exception as transform_error:
                        self.logger.warning(f"Data Division transformation failed: {transform_error}. Using flat structure.")
                
                # SAVE TRANSFORMED AST (after IF/Data nesting)
                transformed_ast_path = output_path_obj.parent / f"{output_path_obj.stem}_transformed.json"
                try:
                    with open(transformed_ast_path, 'w', encoding='utf-8') as f:
                        json.dump(ast_json, f, indent=2)
                    self.logger.info(f"✅ Saved TRANSFORMED AST (IF/Data nested): {transformed_ast_path}")
                except Exception as e:
                    self.logger.error(f"❌ Failed to save transformed AST: {e}", exc_info=True)
                
                # Merge Tree-sitter metadata with our metadata
                tree_sitter_metadata = parser_result.get("metadata", {}) if isinstance(parser_result, dict) else {}
                return {
                    "success": success,
                    "ast": ast_json,
                    "metadata": {
                        "parsed_successfully": success,
                        "source_file": str(cobol_path),
                        "ast_file": str(output_path_obj),
                        "original_ast_file": str(original_ast_path),
                        "transformed_ast_file": str(transformed_ast_path),
                        "source_format": source_format,
                        "if_blocks_transformed": if_blocks_transformed,
                        "data_entries_nested": data_entries_nested,
                        **tree_sitter_metadata  # Include Tree-sitter metadata (parser, lines_parsed, etc.)
                    }
                }
            else:
                self.logger.error(f"AST JSON file was not created: {output_path_obj}")
                self.logger.error(f"Docker STDOUT: {result.stdout}")
                self.logger.error(f"Docker STDERR: {result.stderr}")
                self.logger.error(f"Expected output file: {output_path_obj}")
                self.logger.error(f"Output directory contents: {list(output_path_obj.parent.glob('*'))}")
                raise RuntimeError(f"AST JSON file was not created. Docker output: {result.stdout[:500]}")

        except subprocess.CalledProcessError as e:
            # Capture all available error information
            error_output = e.stderr if e.stderr else e.stdout if e.stdout else "No error output"
            stdout_output = e.stdout if e.stdout else ""
            stderr_output = e.stderr if e.stderr else ""
            
            self.logger.error(f"Docker command failed with return code: {e.returncode}")
            self.logger.error(f"Command: {' '.join(cmd)}")
            self.logger.error(f"STDOUT: {stdout_output}")
            self.logger.error(f"STDERR: {stderr_output}")
            
            # Try to extract more detailed error from output
            detailed_error = error_output
            if "Parse failed" in error_output or "error" in error_output.lower():
                # The error might contain line numbers and details
                detailed_error = error_output
            
            # Check if Docker is available
            docker_check = self._check_docker_available()
            
            log_system_event(
                component="services.parser",
                event_type="DOCKER_PARSE_FAILED",
                message="Docker COBOL parser failed",
                metadata={
                    "cobol_file": str(cobol_path),
                    "error": error_output,
                    "stdout": stdout_output[:1000] if stdout_output else None,
                    "stderr": stderr_output[:1000] if stderr_output else None,
                    "return_code": e.returncode,
                    "docker_cmd": " ".join(cmd),
                    "docker_available": docker_check.get("available", False),
                    "docker_error": docker_check.get("error"),
                },
                level=logging.ERROR,
            )
            return {
                "success": False,
                "ast": None,
                "metadata": {
                    "parsed_successfully": False,
                    "error": detailed_error,
                    "error_details": f"STDOUT: {stdout_output}\nSTDERR: {stderr_output}",
                    "return_code": e.returncode,
                    "docker_available": docker_check.get("available", False),
                    "docker_error": docker_check.get("error"),
                    "source_file": str(cobol_path),
                    "docker_cmd": " ".join(cmd),
                }
            }
        except FileNotFoundError as e:
            # Docker command not found
            error_msg = "Docker command not found. Please ensure Docker is installed and available in PATH."
            self.logger.error(f"{error_msg}: {e}")
            log_system_event(
                component="services.parser",
                event_type="DOCKER_NOT_FOUND",
                message="Docker command not found",
                metadata={
                    "cobol_file": str(cobol_path),
                    "error": str(e),
                },
                level=logging.ERROR,
            )
            return {
                "success": False,
                "ast": None,
                "metadata": {
                    "parsed_successfully": False,
                    "error": error_msg,
                    "source_file": str(cobol_path),
                    "error_type": "DOCKER_NOT_FOUND"
                }
            }
        except Exception as e:
            self.logger.error(f"Error parsing COBOL file: {e}", exc_info=True)
            log_system_event(
                component="services.parser",
                event_type="DOCKER_PARSE_ERROR",
                message="Error during COBOL parsing",
                metadata={
                    "cobol_file": str(cobol_path),
                    "error": str(e),
                    "error_type": type(e).__name__,
                },
                level=logging.ERROR,
            )
            return {
                "success": False,
                "ast": None,
                "metadata": {
                    "parsed_successfully": False,
                    "error": str(e),
                    "error_type": type(e).__name__,
                    "source_file": str(cobol_path)
                }
            }
        finally:
            # Cleanup temporary normalized file if it was created
            if cleanup_temp and cobol_path.exists():
                try:
                    cobol_path.unlink()
                except Exception:
                    pass  # Ignore cleanup errors

    def _normalize_cobol_for_variable_format(self, cobol_code: str) -> str:
        """
        Normalize COBOL code for VARIABLE format parsing.
        
        DEPRECATED: This method is now handled by CobolPreprocessor.
        Kept for backward compatibility but delegates to preprocessor.
        
        Args:
            cobol_code: Original COBOL source code
            
        Returns:
            Normalized COBOL code suitable for VARIABLE format parsing
        """
        # Delegate to preprocessor (which handles comments and COPY statements)
        return self._preprocessor.preprocess(cobol_code)
    
    def _normalize_cobol_for_fixed_format(self, cobol_code: str) -> str:
        """
        Normalize COBOL code for FIXED format parsing.
        
        Handles common issues:
        - Comment lines with leading spaces (* in wrong column)
        - Ensures * comments are in column 7
        - Preserves other formatting
        
        Args:
            cobol_code: Original COBOL source code
            
        Returns:
            Normalized COBOL code suitable for FIXED format parsing
        """
        lines = cobol_code.split('\n')
        normalized_lines = []
        
        for line in lines:
            # Skip empty lines
            if not line.strip():
                normalized_lines.append(line)
                continue
            
            # Check if line has leading spaces followed by *
            # Pattern: "       *" (7+ spaces + *)
            stripped = line.lstrip(' ')
            leading_spaces = len(line) - len(stripped)
            
            # If line starts with * after leading spaces, it's a comment
            if stripped.startswith('*') and leading_spaces > 0:
                # Move * to column 7 (index 6)
                # Column 7 in FIXED format is for indicators
                normalized_line = ' ' * 6 + '*' + stripped[1:]
                normalized_lines.append(normalized_line)
            else:
                # Keep line as-is for Tree-sitter parser
                normalized_lines.append(line)
        
        return '\n'.join(normalized_lines)
    
    def parse_cobol_code(
        self,
        cobol_code: str,
        file_name: str = "temp.cob",
        source_format: str = "VARIABLE",
        output_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Parse COBOL code string using Tree-sitter COBOL parser
        
        Args:
            cobol_code: COBOL source code as string
            file_name: Temporary file name
            source_format: COBOL source format
            output_path: Optional path to save AST JSON
            
        Returns:
            Dictionary with AST and metadata
        """
        # Create temporary COBOL file (normalization will be done by parse_cobol_file)
        with tempfile.NamedTemporaryFile(mode='w', suffix='.cob', delete=False) as temp_cobol:
            temp_cobol.write(cobol_code)
            temp_cobol_path = temp_cobol.name

        try:
            return self.parse_cobol_file(
                cobol_file_path=temp_cobol_path,
                source_format=source_format,
                output_path=output_path
            )
        finally:
            # Clean up temporary file
            Path(temp_cobol_path).unlink(missing_ok=True)


# Public service functions
def parse_cobol_file(
    cobol_file_path: str,
    source_format: str = "VARIABLE",
    output_path: Optional[str] = None
) -> Dict[str, Any]:
    """
    Parse COBOL file to AST using Tree-sitter parser
    
    Args:
        cobol_file_path: Path to COBOL source file
        source_format: COBOL source format (FIXED, VARIABLE, TANDEM)
        output_path: Optional path to save AST JSON
        
    Returns:
        Dictionary with AST and metadata
    """
    service = CobolParserService()
    return service.parse_cobol_file(cobol_file_path, source_format, output_path)


def parse_cobol_code(
    cobol_code: str,
    file_name: str = "temp.cob",
    source_format: str = "VARIABLE",
    output_path: Optional[str] = None
) -> Dict[str, Any]:
    """
    Parse COBOL code string to AST using Tree-sitter parser
    
    Args:
        cobol_code: COBOL source code as string
        file_name: Temporary file name
        source_format: COBOL source format
        output_path: Optional path to save AST JSON
        
    Returns:
        Dictionary with AST and metadata
    """
    service = CobolParserService()
    return service.parse_cobol_code(cobol_code, file_name, source_format, output_path)

