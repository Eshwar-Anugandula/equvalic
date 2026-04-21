"""
Analysis Orchestrator

Orchestrates the complete analysis pipeline: Parse → IR → Summary
"""
import time
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime

from ..core.ir_builder import IRBuilder
from ..core.summarizer import ProgramSummarizer
from .parser_service import ParserService
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.analysis.services.analysis_orchestrator")


class AnalysisOrchestrator:
    """Orchestrates the complete analysis pipeline"""
    
    def __init__(self, output_base_dir: Optional[Path] = None):
        """
        Initialize orchestrator.
        
        Args:
            output_base_dir: Base directory for outputs (defaults to analysis/)
        """
        self.output_base_dir = output_base_dir
        self.logger = logger
        self.parser_service = ParserService()
        self.ir_builder = IRBuilder()
        self.summarizer = ProgramSummarizer()
    
    def analyze_cobol(
        self,
        cobol_code: str,
        file_name: str,
        conversion_id: str,
        output_dir: Path,
        project_name: str,
        source_file_path: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Complete analysis pipeline: Parse → IR → Summary
        
        Args:
            cobol_code: COBOL source code
            file_name: Name of the COBOL file
            conversion_id: Unique conversion identifier
            output_dir: Base output directory
            project_name: Name of the project
            source_file_path: Optional path to original source file (for copybook resolution)
            
        Returns:
            {
                'success': bool,
                'conversion_id': str,
                'output_files': {
                    'ast_path': str,
                    'ir_path': str,
                    'dependency_graph_path': str,
                    'program_summary_path': str
                },
                'errors': List[str],
                'warnings': List[str]
            }
        """
        self.logger.info(f"[AnalysisOrchestrator] Starting analysis for {file_name}")
        self.logger.info(f"[AnalysisOrchestrator]   conversion_id: {conversion_id}")
        self.logger.info(f"[AnalysisOrchestrator]   project_name: {project_name}")
        self.logger.info(f"[AnalysisOrchestrator]   output_dir: {output_dir}")
        self.logger.info(f"[AnalysisOrchestrator]   source_file_path: {source_file_path}")
        self.logger.info(f"[AnalysisOrchestrator]   cobol_code length: {len(cobol_code)} bytes")
        
        errors: List[str] = []
        warnings: List[str] = []
        output_files: Dict[str, str] = {}
        
        # Determine analysis output directory
        analysis_output_dir = output_dir / "analysis" / "analysis" / conversion_id
        self.logger.info(f"[AnalysisOrchestrator]   analysis_output_dir: {analysis_output_dir}")
        
        # Copy original COBOL source into the batch directory so the
        # conversion engine can locate it for traceability (F-05).
        if source_file_path:
            import shutil
            src = Path(source_file_path)
            if src.is_file():
                source_dest_dir = analysis_output_dir / "source"
                source_dest_dir.mkdir(parents=True, exist_ok=True)
                dest = source_dest_dir / src.name
                if not dest.exists():
                    try:
                        shutil.copy2(str(src), str(dest))
                        self.logger.info(
                            f"[AnalysisOrchestrator]   Copied COBOL source to {dest}"
                        )
                    except Exception as e:
                        self.logger.warning(
                            f"[AnalysisOrchestrator]   Failed to copy COBOL source: {e}"
                        )
        
        try:
            # Stage 1: Parse COBOL to AST
            # Always parse fresh AST for each conversion_id - don't reuse old AST files
            # This ensures each conversion run uses the current COBOL code
            self.logger.info(f"[AnalysisOrchestrator] Stage 1: Parsing COBOL to AST [conversion_id={conversion_id}]")
            ast_output_dir = analysis_output_dir / "ast"
            ast_path = ast_output_dir / f"{Path(file_name).stem}_ast.json"
            self.logger.info(f"[AnalysisOrchestrator]   AST output path: {ast_path}")
            
            # Always parse fresh AST - conversion_id ensures unique path per run
            t0 = time.perf_counter()
            parse_result = self.parser_service.parse_cobol_code(
                cobol_code=cobol_code,
                file_name=file_name,
                output_path=ast_path,
                conversion_id=conversion_id,
                source_file_path=source_file_path
            )
            
            self.logger.info(f"[AnalysisOrchestrator]   Parse result: success={parse_result.get('success')}")
            parse_elapsed = time.perf_counter() - t0
            self.logger.info(f"[AnalysisOrchestrator]   ⏱ Parse time: {parse_elapsed:.1f}s for {file_name}")
            
            if not parse_result.get('success'):
                error_msg = f"AST parsing failed: {parse_result.get('error')}"
                errors.append(error_msg)
                self.logger.error(f"[AnalysisOrchestrator]   {error_msg}")
                return {
                    'success': False,
                    'conversion_id': conversion_id,
                    'output_files': output_files,
                    'errors': errors,
                    'warnings': warnings
                }
            
            output_files['ast_path'] = parse_result.get('ast_path', str(ast_path))
            self.logger.info(f"[AnalysisOrchestrator]   ✓ AST generated: {output_files['ast_path']}")
            
            # Stage 2: Build IR from AST
            self.logger.info(f"[AnalysisOrchestrator] Stage 2: Building IR from AST [conversion_id={conversion_id}]")
            ir_output_dir = analysis_output_dir / "ir"
            
            # Check if IR files already exist
            ir_path = ir_output_dir / "IR.json"
            dep_graph_path = ir_output_dir / "dependency_graph.json"
            
            self.logger.info(f"[AnalysisOrchestrator]   IR path: {ir_path}")
            self.logger.info(f"[AnalysisOrchestrator]   Dep graph path: {dep_graph_path}")
            # Always rebuild IR from the AST produced in this run. Skipping when IR.json
            # already existed caused stale IR after COBOL edits (same conversion_id path).
            self.logger.info(f"[AnalysisOrchestrator]   Building IR from AST: {parse_result['ast_path']}")
            t1 = time.perf_counter()
            ir_result = self.ir_builder.build_from_ast(
                ast_path=Path(parse_result['ast_path']),
                conversion_id=conversion_id,
                output_dir=ir_output_dir,
                project_name=project_name
            )

            self.logger.info(f"[AnalysisOrchestrator]   IR build result: success={ir_result.get('success')}")
            ir_elapsed = time.perf_counter() - t1
            self.logger.info(f"[AnalysisOrchestrator]   ⏱ IR build time: {ir_elapsed:.1f}s for {file_name}")

            if not ir_result.get('success'):
                error_msg = f"IR build failed: {ir_result.get('error')}"
                errors.append(error_msg)
                self.logger.error(f"[AnalysisOrchestrator]   {error_msg}")
                return {
                    'success': False,
                    'conversion_id': conversion_id,
                    'output_files': output_files,
                    'errors': errors,
                    'warnings': warnings
                }

            output_files.update(ir_result.get('output_files', {}))
            self.logger.info(f"[AnalysisOrchestrator]   ✓ IR generated: {output_files.get('ir_path')}")
            
            # Stage 2.5: Enrich IR with SQL metadata (NEW!)
            self.logger.info(f"[AnalysisOrchestrator] Stage 2.5: Enriching IR with SQL metadata [conversion_id={conversion_id}]")
            sql_enrichment_success = False
            enriched_ir_data = None
            try:
                from core.ir_enricher import IREnricher
                
                enricher = IREnricher()
                
                # Look for preprocessed file in analysis directory
                preprocessed_dir = analysis_output_dir / "preprocessed"
                preprocessed_file = preprocessed_dir / f"{Path(file_name).stem}_preprocessed.cbl"
                
                self.logger.info(f"[AnalysisOrchestrator]   Looking for preprocessed file: {preprocessed_file}")
                self.logger.info(f"[AnalysisOrchestrator]   Preprocessed file exists: {preprocessed_file.exists()}")
                
                if preprocessed_file.exists():
                    self.logger.info(f"[AnalysisOrchestrator]   Found preprocessed file, enriching IR...")
                    # Get the enriched IR data directly from the enricher (don't reload from disk)
                    enriched_ir_data = enricher.enrich_ir_with_sql(
                        ir_path=Path(output_files['ir_path']),
                        preprocessed_file=preprocessed_file
                    )
                    sql_enrichment_success = True
                    
                    # Verify enrichment worked
                    if enriched_ir_data:
                        sql_count = enriched_ir_data.get('metadata', {}).get('sql_statements', {}).get('count', 0)
                        self.logger.info(f"[AnalysisOrchestrator]   ✓ IR enriched with SQL metadata (count={sql_count})")
                    else:
                        self.logger.warning(f"[AnalysisOrchestrator]   WARNING: enriched_ir_data is None!")
                else:
                    self.logger.info(f"[AnalysisOrchestrator]   No preprocessed file found, skipping SQL enrichment")
                    self.logger.info(f"[AnalysisOrchestrator]   (This is normal for COBOL without embedded SQL)")
            except Exception as e:
                self.logger.warning(f"[AnalysisOrchestrator]   SQL enrichment failed: {e}")
                self.logger.error(f"[AnalysisOrchestrator]   SQL enrichment error details:", exc_info=True)
                warnings.append(f"SQL enrichment failed: {e}")
            
            # Stage 2.6: Classify Program (DISABLED - moved to Batch Orchestrator Stage 6.5)
            # Classification now runs in batch orchestrator AFTER all analysis is complete
            # This ensures SQL enrichment is 100% done before classification runs
            # See: batch_orchestrator.py _stage65_reclassify_programs()
            pass
            
            # Stage 3: Summarize Program
            self.logger.info(f"[AnalysisOrchestrator] Stage 3: Summarizing program [conversion_id={conversion_id}]")
            summary_output_dir = analysis_output_dir / "summary"
            self.logger.info(f"[AnalysisOrchestrator]   Summary output dir: {summary_output_dir}")
            
            t3 = time.perf_counter()
            summary_result = self.summarizer.summarize(
                ir_path=Path(output_files['ir_path']),
                dependency_graph_path=Path(output_files['dependency_graph_path']),
                cobol_code=cobol_code,
                conversion_id=conversion_id,
                output_dir=summary_output_dir,
                project_name=project_name,
                generate_code=False  # Code generation is in Generation Module
            )
            
            self.logger.info(f"[AnalysisOrchestrator]   Summary result: success={summary_result.get('success')}")
            summary_elapsed = time.perf_counter() - t3
            self.logger.info(f"[AnalysisOrchestrator]   ⏱ Summary time: {summary_elapsed:.1f}s for {file_name}")
            
            if not summary_result.get('success'):
                error_msg = summary_result.get('error', 'Unknown summarization error')
                self.logger.error(f"[AnalysisOrchestrator]   Program summarization failed: {error_msg}")
                # Summarization is critical for blueprint design - log as error but don't fail pipeline
                # The generation module can handle missing summary gracefully
                warnings.append(f"Summarization failed: {error_msg}. Blueprint design will proceed without program summary.")
            else:
                summary_output_files = summary_result.get('output_files', {})
                if 'program_summary_path' in summary_output_files:
                    output_files.update(summary_output_files)
                    self.logger.info(f"[AnalysisOrchestrator]   ✓ Program summary generated: {summary_output_files['program_summary_path']}")
                else:
                    self.logger.warning(f"[AnalysisOrchestrator]   Summarization succeeded but no program_summary_path in output_files. Keys: {list(summary_output_files.keys())}")
                    # Try to find summary file (saved as {program_name}_ or {project_name}_program_summary.json)
                    program_name_from_id = conversion_id.replace("batch_", "", 1) if conversion_id.startswith("batch_") else conversion_id
                    for name in (program_name_from_id, project_name):
                        expected_summary_path = summary_output_dir / f"{name}_program_summary.json"
                        if expected_summary_path.exists():
                            output_files['program_summary_path'] = str(expected_summary_path.resolve())
                            self.logger.info(f"[AnalysisOrchestrator]   Found program summary at expected location: {expected_summary_path}")
                            break
                    else:
                        warnings.append(f"Program summary file not found at expected location (tried {program_name_from_id}, {project_name})")
            
            self.logger.info(f"[AnalysisOrchestrator] ✓ Analysis complete for {file_name}")
            total_elapsed = time.perf_counter() - t0
            self.logger.info(f"[AnalysisOrchestrator]   ⏱ TOTAL pipeline: {total_elapsed:.1f}s (parse={parse_elapsed:.1f}s, summary={summary_elapsed:.1f}s) for {file_name}")
            return {
                'success': True,
                'conversion_id': conversion_id,
                'output_files': output_files,
                'errors': errors,
                'warnings': warnings
            }
            
        except Exception as e:
            self.logger.error(f"[AnalysisOrchestrator] Analysis orchestrator error for {file_name}: {e}", exc_info=True)
            errors.append(str(e))
            return {
                'success': False,
                'conversion_id': conversion_id,
                'output_files': output_files,
                'errors': errors,
                'warnings': warnings
            }

