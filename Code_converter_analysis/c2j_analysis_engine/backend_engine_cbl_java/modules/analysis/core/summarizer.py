"""
Program Summarizer for Analysis Module

Wraps the existing program summarization functionality.
Uses rule-based (deterministic) summarization by default for speed.
Falls back to LLM-based summarization if rule-based fails.
"""
import sys
from pathlib import Path
from typing import Dict, Any, Optional

# Add parent directories to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
from core.rule_based_summarizer import rule_based_summarize_cobol_program
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.analysis.core.summarizer")


class ProgramSummarizer:
    """Program Summarizer for Analysis Module"""
    
    def __init__(self):
        """Initialize summarizer"""
        self.logger = logger
    
    def summarize(
        self,
        ir_path: Path,
        dependency_graph_path: Path,
        cobol_code: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str,
        generate_code: bool = False
    ) -> Dict[str, Any]:
        """
        Summarize COBOL program using fast rule-based IR extraction.
        
        Uses deterministic extraction from IR data (~milliseconds per program)
        instead of LLM-based summarization (~10-30s per program).
        
        Args:
            ir_path: Path to IR.json
            dependency_graph_path: Path to dependency_graph.json
            cobol_code: Original COBOL source code
            conversion_id: Conversion ID
            output_dir: Output directory for summary files
            project_name: Project name
            generate_code: Whether to generate Java code (default: False)
            
        Returns:
            {
                'success': bool,
                'output_files': {
                    'program_summary_path': str,
                    'enhanced_dependency_graph_path': Optional[str]
                },
                'error': Optional[str]
            }
        """
        try:
            # Validate input files exist
            if not ir_path.exists():
                error_msg = f"IR file not found: {ir_path}"
                self.logger.error(error_msg)
                return {
                    'success': False,
                    'error': error_msg,
                    'output_files': {}
                }
            
            if not dependency_graph_path.exists():
                error_msg = f"Dependency graph file not found: {dependency_graph_path}"
                self.logger.error(error_msg)
                return {
                    'success': False,
                    'error': error_msg,
                    'output_files': {}
                }
            
            self.logger.info(f"Summarizing program (rule-based): ir={ir_path}, dep_graph={dependency_graph_path}")
            
            # Use fast rule-based summarizer (no LLM calls)
            result = rule_based_summarize_cobol_program(
                ir_file_path=ir_path,
                dependency_graph_file_path=dependency_graph_path,
                cobol_code=cobol_code,
                output_dir=output_dir,
                project_name=project_name,
                generate_code=generate_code,
                conversion_id=conversion_id,
            )
            
            if result.get('success'):
                return self._extract_output_files(result, output_dir, conversion_id, project_name)
            else:
                error_msg = result.get('error', 'Rule-based summarization failed')
                self.logger.error(f"Rule-based summarization failed: {error_msg}")
                
                # Fallback to LLM-based summarizer
                self.logger.info("Falling back to LLM-based summarizer...")
                return self._summarize_with_llm(
                    ir_path, dependency_graph_path, cobol_code,
                    conversion_id, output_dir, project_name, generate_code,
                )
                
        except Exception as e:
            error_msg = f"Summarizer exception: {str(e)}"
            self.logger.error(error_msg, exc_info=True)
            return {
                'success': False,
                'error': error_msg,
                'output_files': {}
            }
    
    def _extract_output_files(
        self,
        result: Dict[str, Any],
        output_dir: Path,
        conversion_id: str,
        project_name: str,
    ) -> Dict[str, Any]:
        """Extract and verify output file paths from a summarization result."""
        output_files: Dict[str, str] = {}
        
        # Extract paths from result - check multiple possible keys
        summary_path = (
            result.get('program_summary_path')
            or result.get('summary_file_path')
            or result.get('summary_path')
        )
        
        # Verify the summary file actually exists
        if summary_path:
            summary_path_obj = Path(summary_path)
            if summary_path_obj.exists():
                output_files['program_summary_path'] = str(summary_path_obj.resolve())
                self.logger.info(f"Program summary file verified: {output_files['program_summary_path']}")
            else:
                self.logger.warning(f"Program summary path returned but file doesn't exist: {summary_path}")
                summary_path = None  # fall through to search below
        
        if not summary_path or 'program_summary_path' not in output_files:
            # Try expected locations
            program_name_from_id = conversion_id.replace("batch_", "", 1) if (conversion_id or "").startswith("batch_") else conversion_id
            for name in (program_name_from_id, project_name):
                expected_path = output_dir / f"{name}_program_summary.json"
                if expected_path.exists():
                    output_files['program_summary_path'] = str(expected_path.resolve())
                    self.logger.info(f"Found program summary at expected location: {expected_path}")
                    break
            else:
                # Also search for UPPERCASE variants (program names are upper-cased in IR)
                for name in (program_name_from_id, project_name):
                    expected_path = output_dir / f"{name.upper()}_program_summary.json"
                    if expected_path.exists():
                        output_files['program_summary_path'] = str(expected_path.resolve())
                        self.logger.info(f"Found program summary at expected location: {expected_path}")
                        break
                else:
                    self.logger.error(f"Program summary file not found in output_dir: {output_dir}")
                    return {
                        'success': False,
                        'error': f"Program summary file not found after generation",
                        'output_files': {}
                    }
        
        if 'enhanced_graph_path' in result:
            output_files['enhanced_dependency_graph_path'] = result['enhanced_graph_path']
        elif 'enhanced_dependency_graph_path' in result:
            output_files['enhanced_dependency_graph_path'] = result['enhanced_dependency_graph_path']
        
        processing_time = result.get('processing_time', 0)
        self.logger.info(f"Summary generated successfully in {processing_time:.3f}s: {output_files.get('program_summary_path')}")
        return {
            'success': True,
            'output_files': output_files
        }
    
    def _summarize_with_llm(
        self,
        ir_path: Path,
        dependency_graph_path: Path,
        cobol_code: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str,
        generate_code: bool,
    ) -> Dict[str, Any]:
        """Fallback: use LLM-based summarizer."""
        try:
            from core.cobol_program_summarizer import summarize_cobol_program as llm_summarize
            result = llm_summarize(
                ir_file_path=ir_path,
                dependency_graph_file_path=dependency_graph_path,
                cobol_code=cobol_code,
                output_dir=output_dir,
                project_name=project_name,
                llm=None,
                generate_code=generate_code,
                conversion_id=conversion_id,
            )
            if result.get('success'):
                return self._extract_output_files(result, output_dir, conversion_id, project_name)
            else:
                error_msg = result.get('error', 'LLM summarization failed')
                self.logger.error(f"LLM summarization also failed: {error_msg}")
                return {'success': False, 'error': error_msg, 'output_files': {}}
        except Exception as e:
            error_msg = f"LLM summarizer fallback exception: {str(e)}"
            self.logger.error(error_msg, exc_info=True)
            return {'success': False, 'error': error_msg, 'output_files': {}}

