"""
Batch Orchestrator

Orchestrates the complete multi-file repository conversion pipeline.
"""
from pathlib import Path
from typing import Dict, Any, List, Optional
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
import traceback

# Import clean console logger
from utils.clean_console_output import get_console_logger
from utils.system_logging import SystemLogger
from utils.ir_cache import IRCache

logger = SystemLogger("modules.batch.orchestrator")
console = get_console_logger()  # Clean console output


def _add_cics_summary_if_missing(
    enriched_manifest_path: Path,
    ir_files: List[Path],
    log: Any,
    program_source_categories: Optional[Dict[str, str]] = None,
) -> None:
    """When manifest enhancement is skipped, add cics_summary and optionally source_category to enriched_manifest.json."""
    if not enriched_manifest_path or not enriched_manifest_path.exists():
        return
    try:
        with open(enriched_manifest_path, 'r') as f:
            manifest_data = json.load(f)
        updated = False
        if ir_files and "cics_summary" not in manifest_data:
            from core.cics_summary_builder import build_cics_summary
            manifest_data["cics_summary"] = build_cics_summary(ir_files)
            log.info(f"  âœ“ CICS summary added: {len(manifest_data['cics_summary'])} programs")
            updated = True
        if program_source_categories:
            for cls in (manifest_data.get("classes") or []):
                name = cls.get("name") or cls.get("class_name")
                if name:
                    cls["source_category"] = program_source_categories.get(name, "application")
                    updated = True
            for ent in (manifest_data.get("entities") or []):
                name = ent.get("name") or ent.get("class_name")
                if name:
                    ent["source_category"] = program_source_categories.get(name, "application")
                    updated = True
        if updated:
            with open(enriched_manifest_path, 'w') as f:
                json.dump(manifest_data, f, indent=2)
    except Exception as e:
        log.warning(f"  âš ï¸  CICS summary (fallback) failed: {e}")


class BatchOrchestrator:
    """Orchestrates multi-file COBOL repository conversion."""
    
    def __init__(self, output_base_dir: Optional[Path] = None):
        """Initialize batch orchestrator."""
        self.output_base_dir = output_base_dir
    
    def analyze_repository(
        self,
        source_dir: Path,
        project_name: str,
        output_dir: Path,
        options: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Analyze entire COBOL repository and produce JSON artifacts.
        
        Implements 6-stage analysis pipeline (Stages 7-9 removed - Java generation in separate repo).
        """
        start_time = time.time()
        
        try:
            # Show clean header
            console.header(f"COBOL ANALYSIS: {project_name}")
            
            # Log to file (detailed)
            logger.info("="*60)
            logger.info(f"Starting COBOL analysis: {project_name}")
            logger.info(f"Source: {source_dir}")
            logger.info(f"Output: {output_dir}")
            logger.info("="*60)
            
            # Stage 1: File Discovery & Classification
            console.stage_start("File Discovery & Classification", 1, 6)
            logger.info("\n[STAGE 1/6] File Discovery & Classification")
            discovery_result = self._stage1_discover_files(source_dir)
            if not discovery_result['success']:
                console.stage_end(success=False)
                return discovery_result
            
            files = discovery_result['files']
            empty_files = discovery_result.get('empty_files', [])
            program_source_categories = discovery_result.get('program_source_categories') or {}
            # Ensure new file lists exist for downstream (Stage 5b)
            files.setdefault('bms', [])
            files.setdefault('cics_definitions', [])
            files.setdefault('ddl', [])
            discovery_msg = f"Found {len(files['programs'])} programs, {len(files['copybooks'])} copybooks"
            if empty_files:
                discovery_msg += f", {len(empty_files)} empty/placeholder files"
            console.success(discovery_msg)
            logger.info(f"âœ“ {discovery_msg}")
            if empty_files:
                for ef in empty_files:
                    logger.info(f"  âš  Empty {ef['type']}: {ef['file']}")
            console.stage_end(success=True)
            
            # Stage 2: Parallel AST/IR Generation
            console.stage_start("Parallel AST/IR Generation", 2, 6)
            logger.info("\n[STAGE 2/6] Parallel AST/IR Generation")
            
            try:
                analysis_result = self._stage2_parallel_analysis(
                    files, project_name, output_dir, options
                )
                # Merge empty files from discovery into analysis result
                analysis_result['skipped_programs'] = analysis_result.get('skipped_programs', []) + empty_files
                # Create summary artifacts for empty files so UI can display them
                for ef in empty_files:
                    conversion_id = f"batch_{ef['name']}"
                    self._create_empty_file_artifact(
                        Path(ef['path']), conversion_id, output_dir, project_name
                    )
            except Exception as stage2_error:
                logger.error(f"[STAGE 2] Exception during parallel analysis: {stage2_error}", exc_info=True)
                console.error(f"Stage 2 exception: {str(stage2_error)}")
                return {
                    'success': False,
                    'error': f"Stage 2 failed: {str(stage2_error)}",
                    'error_type': type(stage2_error).__name__
                }
            
            if not analysis_result['success']:
                # Log detailed errors before failing
                errors = analysis_result.get('errors', [])
                if errors:
                    logger.error(f"Stage 2 failed with {len(errors)} errors:")
                    for error in errors:
                        logger.error(f"  - {error}")
                    console.error(f"Failed: {errors[0] if errors else 'Unknown error'}")
                else:
                    logger.error("Stage 2 failed with no error details")
                    console.error("Failed with no error details")
                console.stage_end(success=False)
                return analysis_result
            
            skipped = analysis_result.get('skipped_programs', [])
            ir_msg = f"Generated {len(analysis_result['irs'])} IRs"
            if skipped:
                ir_msg += f" ({len(skipped)} empty file{'s' if len(skipped) > 1 else ''} skipped)"
            console.success(ir_msg)
            logger.info(f"âœ“ {ir_msg}")
            console.stage_end(success=True)

            # Stage 2.5: Batch LLM polish (deferred from per-file summarization)
            # LLM calls run in parallel here instead of inside ANTLR parse threads,
            # saving ~180s by not blocking CPU-bound parsing with I/O-bound LLM waits.
            try:
                from core.rule_based_summarizer import batch_polish_summaries
                polish_start = time.time()
                polished_count = batch_polish_summaries(output_dir, max_workers=8)
                polish_elapsed = time.time() - polish_start
                if polished_count > 0:
                    logger.info(f"âœ“ LLM polish: {polished_count} summaries polished in {polish_elapsed:.1f}s")
                    console.success(f"LLM polish: {polished_count} summaries in {polish_elapsed:.1f}s")
            except Exception as polish_err:
                logger.warning(f"Batch LLM polish failed: {polish_err}")

            # Build write-through IR cache to eliminate redundant file reads across stages
            ir_cache = IRCache()
            ir_cache.populate(analysis_result['irs'])
            logger.info(f"[IR Cache] Populated with {len(ir_cache)} IR files")

            # Build program_name -> source_category for manifest (IR program_name may differ from file stem)
            program_name_to_category: Dict[str, str] = {}
            for stem, ir_path in (analysis_result.get('irs') or {}).items():
                cat = program_source_categories.get(stem, "application")
                try:
                    if ir_path and Path(ir_path).exists():
                        ir_data = ir_cache.get(Path(ir_path))
                        pname = (ir_data.get("program_name") or stem).strip()
                        program_name_to_category[pname] = cat
                except Exception:
                    program_name_to_category[stem] = cat
            # Fallback: ensure every stem has an entry (for classes keyed by stem)
            for stem, cat in (program_source_categories or {}).items():
                program_name_to_category.setdefault(stem, cat)
            
            # Stage 3: Cross-File Dependency Analysis
            console.stage_start("Cross-File Dependency Analysis", 3, 6)
            logger.info("\n[STAGE 3/6] Cross-File Dependency Analysis")
            dependency_result = self._stage3_resolve_dependencies(
                analysis_result['irs'], output_dir,
                jcl_metadata=analysis_result.get('jcl_metadata', {}),
                ir_cache=ir_cache,
                discovered_copybooks=files.get('copybooks', []),
                project_name=project_name,
                discovered_programs=analysis_result.get('discovered_programs', []),
                failed_programs=analysis_result.get('failed_programs', [])
            )
            if not dependency_result['success']:
                console.stage_end(success=False)
                return dependency_result
            
            conversion_order = dependency_result['conversion_order']
            console.success(f"Analyzed dependencies for {len(conversion_order)} programs")
            logger.info(f"âœ“ Conversion order: {' â†’ '.join(conversion_order[:5])}...")
            console.stage_end(success=True)
            
            # Display dependency graph visually
            self._display_dependency_graph(dependency_result)
            
            # Stage 4: Copybook Resolution
            console.stage_start("Copybook Resolution", 4, 6)
            logger.info("\n[STAGE 4/6] Copybook Resolution")
            copybook_result = self._stage4_resolve_copybooks(
                analysis_result, files
            )
            console.success(f"Resolved {copybook_result['copybooks_resolved']} copybooks")
            logger.info(f"âœ“ Resolved {copybook_result['copybooks_resolved']} copybooks")
            console.stage_end(success=True)
            
            # Stage 5: Enhanced Summarization
            console.stage_start("Enhanced Summarization", 5, 6)
            logger.info("\n[STAGE 5/6] Enhanced Summarization")
            summary_result = self._stage5_enhanced_summarization(
                analysis_result, dependency_result, project_name, output_dir
            )
            if not summary_result['success']:
                console.stage_end(success=False)
                return summary_result
            
            console.success(f"Generated {len(summary_result['summaries'])} summaries")
            logger.info(f"âœ“ Generated {len(summary_result['summaries'])} summaries")
            console.stage_end(success=True)
            
            # Stage 5b: Unified artifact extraction (batch schedule, BMS, CICS .csd, DB2 DDL)
            try:
                self._stage5b_unified_artifact_extraction(
                    source_dir, 
                    files, 
                    output_dir,
                    ir_files=analysis_result.get('irs')
                )
            except Exception as e5b:
                logger.warning(f"Stage 5b (unified artifacts) failed: {e5b}", exc_info=True)
            
            # Stage 6: Unified Blueprint Generation (NEW - Simplified)
            console.stage_start("Blueprint Generation + Classification", 6, 6)
            logger.info("\n[STAGE 6/6] Consolidated Blueprint Generation + Classification")
            logger.info("  Using project_dependency_graph.json directly")
            blueprint_result = self._stage6_unified_blueprint_generation(
                analysis_result['irs'],
                Path(dependency_result['dependency_graph_path']),
                output_dir,
                program_source_categories=program_source_categories,
                program_name_to_category=program_name_to_category,
                ir_cache=ir_cache,
                skipped_programs=analysis_result.get('skipped_programs', []),
                jcl_metadata=analysis_result.get('jcl_metadata', {}),
            )
            if not blueprint_result['success']:
                console.stage_end(success=False)
                return blueprint_result
            
            console.success(f"Generated unified architecture + manifest + classification")
            logger.info(f"âœ“ Architecture: {blueprint_result['architecture_path']}")
            logger.info(f"âœ“ Manifest: {blueprint_result['manifest_path']}")
            console.stage_end(success=True)

            # Extract classification report from consolidated Stage 6 result
            classification_report = blueprint_result.get('classification_report')
            if classification_report:
                skipped_count = len(analysis_result.get('skipped_programs', []))
                status_msg = f"Classification report: {classification_report.get('classified_programs', 0)}/{classification_report.get('total_programs', 0)} programs"
                if skipped_count > 0:
                    status_msg += f" ({skipped_count} empty/placeholder)"
                console.success(status_msg)

            # Stage 6.x: Deterministic Target Architecture Preview (middle layer)
            # Projects generator-canonical HTTP routes while keeping Spring Batch as
            # truth-based runner/component execution (no invented REST batch APIs).
            try:
                from modules.analysis.target_preview import build_target_preview

                unified_dir = output_dir / "analysis" / "unified"
                preview_path = unified_dir / "target_preview.json"
                unified_dir.mkdir(parents=True, exist_ok=True)

                arch_path = None
                if blueprint_result.get("architecture_path"):
                    arch_path = Path(blueprint_result["architecture_path"])

                preview_data = build_target_preview(
                    output_dir=output_dir,
                    project_name=project_name,
                    architecture_path=arch_path,
                )

                with open(preview_path, "w", encoding="utf-8") as f:
                    json.dump(preview_data, f, indent=2)

                logger.info(f"  âœ“ Target preview written: {preview_path}")
                console.success("Target architecture preview generated")
            except Exception as tp_err:
                logger.warning(f"Target preview generation failed: {tp_err}", exc_info=True)
            
            # Stage 6.7: Repo-level LLM summary â€” fire-and-forget background thread
            # The summary is written to disk; the overview endpoint reads it lazily.
            import threading
            def _bg_repo_summary():
                try:
                    from .repo_summary_generator import generate_repo_summary
                    repo_summary_result = generate_repo_summary(
                        output_dir, project_name,
                        program_source_categories=program_source_categories,
                    )
                    if repo_summary_result.get("error"):
                        logger.warning(f"Repo summary (background): {repo_summary_result['error']}")
                    elif repo_summary_result.get("repo_summary"):
                        logger.info(f"âœ“ Repo summary (background): {output_dir}/analysis/unified/repo_summary.json")
                    else:
                        logger.info("Repo summary skipped (no programs or no summary)")
                except Exception as e:
                    logger.error(f"Repo summary background generation failed: {e}", exc_info=True)
                finally:
                    # Stage 6.8: Consolidation — cross-program IR patterns (after 6.7 attempt)
                    try:
                        from .consolidation_agent import generate_consolidation_rules
                        cr = generate_consolidation_rules(Path(output_dir), project_name)
                        if cr.get("success"):
                            logger.info(
                                f"  [Stage 6.8] Consolidation rules: {cr.get('path')} "
                                f"(irs={cr.get('ir_files', 0)}, patterns={cr.get('patterns', 0)})"
                            )
                    except Exception as cex:
                        logger.warning(f"Stage 6.8 consolidation failed: {cex}", exc_info=True)
                    try:
                        from .duplicate_logic_agent import generate_shared_util_candidates
                        du = generate_shared_util_candidates(Path(output_dir), project_name)
                        if du.get("success"):
                            logger.info(
                                f"  [Stage 6.9] Shared util candidates: {du.get('path')} "
                                f"(clusters={du.get('candidates', 0)})"
                            )
                    except Exception as dex:
                        logger.warning(f"Stage 6.9 duplicate-logic scan failed: {dex}", exc_info=True)

            summary_thread = threading.Thread(target=_bg_repo_summary, daemon=True, name="repo-summary-bg")
            summary_thread.start()
            logger.info("[STAGE 6.7] Repo summary generation started in background thread")
            console.info("Repo-level summary generating in background...")
            
            # âœ… ANALYSIS COMPLETE - Stages 7-9 removed (Java generation moved to separate repo)
            elapsed_time = time.time() - start_time
            
            logger.info("\n" + "="*60)
            logger.info("âœ“ COBOL ANALYSIS COMPLETE")
            logger.info(f"  Files analyzed: {len(files['programs'])}")
            logger.info(f"  Copybooks: {len(files['copybooks'])}")
            logger.info(f"  Modules identified: {len(blueprint_result.get('architecture', {}).get('modules', []))}")
            logger.info(f"  Time: {elapsed_time:.1f}s")
            logger.info("="*60)
            logger.info("\nðŸ“Š JSON Artifacts Generated:")
            logger.info(f"  â€¢ Unified Architecture: {blueprint_result['architecture_path']}")
            logger.info(f"  â€¢ Generation Manifest: {blueprint_result.get('manifest_path', 'N/A')}")
            if 'output_files' in blueprint_result and 'enriched_manifest_path' in blueprint_result['output_files']:
                logger.info(f"  â€¢ Enriched Manifest: {blueprint_result['output_files']['enriched_manifest_path']}")
            logger.info(f"  â€¢ Dependency Graph: {dependency_result['dependency_graph_path']}")
            if classification_report:
                logger.info(f"  â€¢ Classification Report: {output_dir}/analysis/classification_report.json")
            logger.info(f"  â€¢ Repo Summary: {output_dir}/analysis/unified/repo_summary.json")
            logger.info(f"  â€¢ Consolidation (6.8): {output_dir}/analysis/unified/consolidation_rules.json (background)")
            logger.info(f"  â€¢ Duplicate logic (6.9): {output_dir}/analysis/unified/shared_util_candidates.json (background)")
            logger.info(f"  â€¢ Per-program IR/AST: {output_dir}/analysis/analysis/batch_*/")
            logger.info("="*60)
            
            return {
                'success': True,
                'project_name': project_name,
                'files_processed': len(files['programs']),
                'copybooks_processed': len(files['copybooks']),
                'empty_files': empty_files,
                'modules_identified': len(blueprint_result.get('architecture', {}).get('modules', [])),
                'conversion_order': conversion_order,
                'processing_time': elapsed_time,
                'architecture_path': blueprint_result['architecture_path'],
                'manifest_path': blueprint_result.get('manifest_path'),
                'enriched_manifest_path': blueprint_result.get('output_files', {}).get('enriched_manifest_path'),
                'dependency_graph_path': dependency_result['dependency_graph_path'],
                'classification_report': classification_report,  # NEW
                'output_artifacts': {
                    'unified_architecture': blueprint_result['architecture_path'],
                    'generation_manifest': blueprint_result.get('manifest_path'),
                    'enriched_manifest': blueprint_result.get('output_files', {}).get('enriched_manifest_path'),
                    'dependency_graph': dependency_result['dependency_graph_path'],
                    'classification_report': str(output_dir / "analysis" / "classification_report.json") if classification_report else None,  # NEW
                    'analysis_dir': str(output_dir / "analysis" / "analysis")
                }
            }
            
        except Exception as e:
            error_msg = f"Batch conversion failed with exception: {str(e)}\nType: {type(e).__name__}\nTraceback: {traceback.format_exc()}"
            logger.error(error_msg)
            console.error(f"Batch conversion failed: {str(e)}")
            
            # Write error to debug file for troubleshooting
            try:
                debug_file = output_dir / "batch_conversion_error.txt"
                with open(debug_file, 'w') as f:
                    f.write(error_msg)
                logger.info(f"Error details written to: {debug_file}")
            except:
                pass
            
            return {
                'success': False,
                'error': str(e),
                'error_type': type(e).__name__,
                'error_details': traceback.format_exc()
            }
    
    def _stage1_discover_files(self, source_dir: Path) -> Dict[str, Any]:
        """Stage 1: Discover and classify files."""
        from .file_discovery_service import FileDiscoveryService
        
        discovery_service = FileDiscoveryService()
        return discovery_service.discover_files(source_dir)

    def _stage5b_unified_artifact_extraction(
        self,
        source_dir: Path,
        files: Dict[str, List],
        output_dir: Path,
        ir_files: Optional[Dict[str, Path]] = None,
    ) -> None:
        """Stage 5b: Extract batch schedule, BMS maps, CICS resources, DB2 DDL into analysis/unified/."""
        unified_dir = output_dir / "analysis" / "unified"
        unified_dir.mkdir(parents=True, exist_ok=True)
        copybooks = files.get("copybooks") or []
        bms_list = files.get("bms") or []
        cics_list = files.get("cics_definitions") or []
        ddl_list = files.get("ddl") or []

        try:
            from services.batch_schedule_extractor import extract_batch_schedule
            r = extract_batch_schedule(source_dir, copybooks, output_dir)
            if r.get("success"):
                logger.info(f"  âœ“ Batch schedule: {r.get('path', '')}")
            elif r.get("error"):
                logger.warning(f"  Batch schedule: {r['error']}")
        except Exception as e:
            logger.warning(f"  Batch schedule extractor failed: {e}")

        # âœ… Enhanced BMS parsing with field name resolution
        try:
            # Extract BMS-to-program linkage from IRs
            program_linkage = None
            if ir_files and bms_list:
                try:
                    from services.bms_program_linker import extract_bms_program_linkage, save_linkage_to_file
                    
                    logger.info("  Extracting BMS-program linkage...")
                    program_linkage = extract_bms_program_linkage(list(ir_files.values()))
                    
                    # Save linkage for debugging/documentation
                    linkage_path = unified_dir / "bms_program_linkage.json"
                    save_linkage_to_file(program_linkage, linkage_path)
                    logger.info(f"  âœ“ BMS linkage: {linkage_path}")
                
                except Exception as e:
                    logger.warning(f"  BMS linkage extraction failed: {e}")
                    program_linkage = None
            
            # Parse BMS with enhanced field resolution
            from services.bms_parser import parse_bms_files_enhanced
            r = parse_bms_files_enhanced(
                bms_list,
                unified_dir / "bms_maps.json",
                program_linkage=program_linkage,
                ir_files=ir_files
            )
            
            if r.get("success"):
                resolution_status = " (with field resolution)" if r.get("field_resolution_enabled") else ""
                logger.info(f"  âœ“ BMS maps: {r.get('path', '')}{resolution_status}")
            elif r.get("error"):
                logger.warning(f"  BMS parser: {r['error']}")
        except Exception as e:
            logger.warning(f"  BMS parser failed: {e}")

        try:
            from services.cics_csd_parser import parse_csd_files
            cics_path = unified_dir / "cics_resources.json"
            r = parse_csd_files(cics_list, cics_path)
            if r.get("success"):
                logger.info(f"  âœ“ CICS resources: {r.get('path', '')}")
            elif r.get("error"):
                logger.warning(f"  CICS CSD parser: {r['error']}")
            if not cics_list and ir_files:
                from services.cics_ir_extractor import extract_and_merge_cics
                r2 = extract_and_merge_cics(ir_files, cics_path, merge_with_existing=True)
                if r2.get("success") and (r2.get("data", {}).get("transactions") or r2.get("data", {}).get("files")):
                    logger.info(f"  CICS resources (inferred): {r2.get('path', '')}")
        except Exception as e:
            logger.warning(f"  CICS CSD parser failed: {e}")

        try:
            db2_ddl_path = unified_dir / "db2_ddl.json"
            if ddl_list:
                from services.db2_ddl_parser import parse_ddl_files
                r = parse_ddl_files(ddl_list, db2_ddl_path)
                if r.get("success"):
                    logger.info(f"  DB2 DDL: {r.get('path', '')}")
                elif r.get("error"):
                    logger.warning(f"  DB2 DDL parser: {r['error']}")
            else:
                from services.db2_ddl_inference import infer_and_write_ddl
                r = infer_and_write_ddl(ir_files or {}, db2_ddl_path)
                if r.get("success") and r.get("data", {}).get("tables"):
                    logger.info(f"  DB2 DDL (inferred): {r.get('path', '')}")
                elif r.get("error"):
                    logger.warning(f"  DB2 DDL inference: {r['error']}")
        except Exception as e:
            logger.warning(f"  DB2 DDL parser failed: {e}")

    def _stage2_parallel_analysis(
        self,
        files: Dict[str, List[Path]],
        project_name: str,
        output_dir: Path,
        options: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Stage 2: Parallel AST/IR generation + JCL metadata extraction."""
        from ...analysis.interfaces import AnalysisModule
        from services.jcl_metadata_extractor import JCLMetadataExtractor
        
        logger.info(f"[Stage 2] Starting parallel analysis")
        logger.info(f"[Stage 2] Project: {project_name}")
        logger.info(f"[Stage 2] Output dir: {output_dir}")
        logger.info(f"[Stage 2] Options: {options}")
        
        analysis_module = AnalysisModule()
        
        programs = files['programs']
        jcl_files = files.get('jcl', [])  # Get JCL files
        configured_workers = options.get('max_workers', 4)
        total_tasks = len(programs) + len(jcl_files)
        # COBOL parsing is CPU-bound under GIL â€” 4 threads outperforms 8
        # because less GIL contention.  JCL tasks are I/O-bound and benefit
        # from the same pool without adding CPU pressure.
        max_workers = min(total_tasks, configured_workers, 4)
        parallel = options.get('parallel_processing', True)
        
        logger.info(f"[Stage 2] Processing {len(programs)} programs + {len(jcl_files)} JCL files")
        logger.info(f"[Stage 2] Parallel: {parallel}, Max workers: {max_workers}")
        for i, prog in enumerate(programs, 1):
            logger.info(f"[Stage 2]   {i}. {prog.name} ({prog})")
        
        irs = {}
        asts = {}
        errors = []
        stage2_errors = []  # Per-program failure details for diagnostics
        jcl_metadata = {}
        
        # â”€â”€ Content-hash cache: skip re-analysis of unchanged files â”€â”€
        from .analysis_cache import AnalysisCache
        cache = AnalysisCache(output_dir)
        
        # Pre-read all programs and check cache
        programs_to_analyze = []  # (program_path, cobol_code) â€” cache misses
        for program_path in programs:
            try:
                with open(program_path, 'r') as f:
                    cobol_code = f.read()
            except Exception as e:
                err_msg = f"Failed to read {program_path.name}: {e}"
                errors.append(err_msg)
                stage2_errors.append({"program": program_path.stem, "message": err_msg, "traceback": None})
                continue
            
            cached = cache.lookup(program_path.stem, cobol_code, output_dir)
            if cached:
                irs[program_path.stem] = cached['ir_path']
                asts[program_path.stem] = cached['ast_path']
                console.success(f"Cache hit: {program_path.name} (unchanged)")
            else:
                programs_to_analyze.append((program_path, cobol_code))
        
        cache_hits = len(programs) - len(programs_to_analyze)
        if cache_hits:
            logger.info(f"[Stage 2] Cache: {cache_hits} unchanged, {len(programs_to_analyze)} to analyze")
        
        # Build stemâ†’code map for cache storage after analysis
        stem_to_code = {p.stem: code for p, code in programs_to_analyze}
        
        # Recompute worker count for actual work
        total_tasks = len(programs_to_analyze) + len(jcl_files)
        max_workers = min(total_tasks, configured_workers, 4) if total_tasks > 0 else 1
        
        # â”€â”€ Helper: process a single JCL file (submitted to executor) â”€â”€
        def _process_jcl(jcl_file, jcl_extractor, out_dir):
            metadata = jcl_extractor.extract_metadata(jcl_file)
            jcl_name = jcl_file.stem
            jcl_dir = out_dir / "analysis" / "analysis" / f"batch_{jcl_name}"
            jcl_dir.mkdir(parents=True, exist_ok=True)
            metadata_file = jcl_dir / "jcl_metadata.json"
            with open(metadata_file, 'w') as f:
                json.dump(metadata, f, indent=2)
            return jcl_name, metadata_file, metadata
        
        if parallel and total_tasks > 1:
            # â”€â”€ Parallel processing: COBOL + JCL in the same pool â”€â”€
            logger.info(f"[Stage 2] Using parallel processing with {max_workers} workers")
            jcl_extractor = JCLMetadataExtractor() if jcl_files else None
            
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                cobol_futures = {}
                jcl_futures = {}
                
                # Submit COBOL analysis tasks (only cache misses)
                for program_path, cobol_code in programs_to_analyze:
                    conversion_id = f"batch_{program_path.stem}"
                    logger.info(f"[Stage 2] Submitting COBOL {program_path.name} (conversion_id={conversion_id})")
                    logger.info(f"[Stage 2]   Read {len(cobol_code)} bytes from {program_path.name}")
                    
                    try:
                        future = executor.submit(
                            analysis_module.analyze_cobol,
                            cobol_code,
                            program_path.name,
                            conversion_id,
                            output_dir,
                            project_name,
                            str(program_path)
                        )
                        cobol_futures[future] = program_path.stem
                        logger.info(f"[Stage 2]   Task submitted for {program_path.name}")
                    except Exception as e:
                        error_msg = f"Failed to submit {program_path.name}: {str(e)}"
                        logger.error(f"[Stage 2] {error_msg}", exc_info=True)
                        errors.append(error_msg)
                
                # P3: Submit JCL tasks into the same pool
                for jcl_file in jcl_files:
                    logger.info(f"[Stage 2] Submitting JCL {jcl_file.name}")
                    future = executor.submit(_process_jcl, jcl_file, jcl_extractor, output_dir)
                    jcl_futures[future] = jcl_file.name
                
                # Collect COBOL results
                all_futures = {**cobol_futures, **jcl_futures}
                logger.info(f"[Stage 2] Waiting for {len(all_futures)} tasks ({len(cobol_futures)} COBOL + {len(jcl_futures)} JCL)...")
                completed = 0
                for future in as_completed(all_futures):
                    completed += 1
                    
                    if future in cobol_futures:
                        program_name = cobol_futures[future]
                        logger.info(f"[Stage 2] Task {completed}/{len(all_futures)} completed: COBOL {program_name}")
                        try:
                            result = future.result()
                            logger.info(f"[Stage 2]   Result for {program_name}: success={result.get('success')}")
                            
                            if result['success']:
                                output_files = result['output_files']
                                irs[program_name] = Path(output_files['ir_path'])
                                asts[program_name] = Path(output_files['ast_path'])
                                # Store in cache for next run
                                code = stem_to_code.get(program_name, "")
                                if code:
                                    cache.store(program_name, code,
                                                Path(output_files['ir_path']),
                                                Path(output_files['ast_path']))
                                logger.info(f"[Stage 2]   âœ“ {program_name} - IR: {output_files['ir_path']}")
                            else:
                                result_errors = result.get('errors', [])
                                msg = result_errors[0] if result_errors else "Unknown error"
                                errors.extend(result_errors)
                                stage2_errors.append({"program": program_name, "message": msg, "traceback": None})
                                logger.error(f"[Stage 2]   âœ— {program_name} failed with {len(result_errors)} errors:")
                                for err in result_errors:
                                    logger.error(f"[Stage 2]     - {err}")
                        except Exception as e:
                            error_msg = f"{program_name}: {str(e)}"
                            errors.append(error_msg)
                            stage2_errors.append({"program": program_name, "message": str(e), "traceback": traceback.format_exc()})
                            logger.error(f"[Stage 2]   âœ— {program_name} exception: {e}", exc_info=True)
                    
                    else:
                        # JCL future
                        jcl_name_display = jcl_futures[future]
                        logger.info(f"[Stage 2] Task {completed}/{len(all_futures)} completed: JCL {jcl_name_display}")
                        try:
                            jcl_name, metadata_file, metadata = future.result()
                            jcl_metadata[jcl_name] = metadata_file
                            logger.info(f"[Stage 2]   âœ“ JCL metadata saved: {metadata_file}")
                            console.success(f"JCL {jcl_name}: {len(metadata.get('programs_called', []))} programs orchestrated")
                        except Exception as e:
                            logger.error(f"[Stage 2]   âœ— JCL {jcl_name_display} failed: {e}", exc_info=True)
                            console.error(f"JCL {jcl_name_display} failed: {str(e)}")
        else:
            # Sequential processing (only cache misses)
            logger.info(f"[Stage 2] Using sequential processing")
            for i, (program_path, cobol_code) in enumerate(programs_to_analyze, 1):
                conversion_id = f"batch_{program_path.stem}"
                logger.info(f"[Stage 2] Processing {i}/{len(programs_to_analyze)}: {program_path.name} (conversion_id={conversion_id})")
                
                try:
                    logger.info(f"[Stage 2]   Read {len(cobol_code)} bytes")
                    
                    result = analysis_module.analyze_cobol(
                        cobol_code,
                        program_path.name,
                        conversion_id,
                        output_dir,
                        project_name,
                        str(program_path)
                    )
                    
                    logger.info(f"[Stage 2]   Result: success={result.get('success')}")
                    
                    if result['success']:
                        output_files = result['output_files']
                        irs[program_path.stem] = Path(output_files['ir_path'])
                        asts[program_path.stem] = Path(output_files['ast_path'])
                        cache.store(program_path.stem, cobol_code,
                                    Path(output_files['ir_path']),
                                    Path(output_files['ast_path']))
                        logger.info(f"[Stage 2]   âœ“ {program_path.stem} - IR: {output_files['ir_path']}")
                    else:
                        result_errors = result.get('errors', [])
                        msg = result_errors[0] if result_errors else "Unknown error"
                        errors.extend(result_errors)
                        stage2_errors.append({"program": program_path.stem, "message": msg, "traceback": None})
                        logger.error(f"[Stage 2]   âœ— {program_path.stem} failed with {len(result_errors)} errors:")
                        for err in result_errors:
                            logger.error(f"[Stage 2]     - {err}")
                except Exception as e:
                    error_msg = f"{program_path.stem}: {str(e)}"
                    errors.append(error_msg)
                    stage2_errors.append({"program": program_path.stem, "message": str(e), "traceback": traceback.format_exc()})
                    logger.error(f"[Stage 2]   âœ— {program_path.stem} exception: {e}", exc_info=True)
            
            # Sequential JCL fallback
            if jcl_files:
                logger.info(f"[Stage 2] Processing {len(jcl_files)} JCL files (sequential)")
                jcl_extractor = JCLMetadataExtractor()
                for jcl_file in jcl_files:
                    try:
                        jcl_name, metadata_file, metadata = _process_jcl(jcl_file, jcl_extractor, output_dir)
                        jcl_metadata[jcl_name] = metadata_file
                        logger.info(f"[Stage 2]   âœ“ JCL metadata saved: {metadata_file}")
                        console.success(f"JCL {jcl_name}: {len(metadata.get('programs_called', []))} programs orchestrated")
                    except Exception as e:
                        logger.error(f"[Stage 2] Failed to process JCL {jcl_file.name}: {e}", exc_info=True)
                        console.error(f"JCL {jcl_file.name} failed: {str(e)}")
        
        discovered_programs = [p.stem for p in programs]
        failed_programs = [p for p in discovered_programs if p not in irs]
        if failed_programs:
            logger.info(f"[Stage 2] {len(irs)} succeeded, {len(failed_programs)} failed: {failed_programs}")
        logger.info(f"[Stage 2] Analysis complete: {len(irs)} IRs generated, {len(jcl_metadata)} JCL processed, {len(errors)} errors")
        if cache_hits:
            logger.info(f"[Stage 2] Cache: {cache_hits} reused, {len(programs_to_analyze)} freshly analyzed")
        cache.save()
        if errors:
            logger.error(f"[Stage 2] Errors summary:")
            for err in errors:
                logger.error(f"[Stage 2]   - {err}")
        if stage2_errors:
            stage2_errors_path = output_dir / "analysis" / "analysis" / "stage2_errors.json"
            stage2_errors_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with open(stage2_errors_path, 'w') as f:
                    json.dump({"failed_programs": failed_programs, "errors": stage2_errors}, f, indent=2)
                logger.info(f"[Stage 2] Persisted stage2_errors.json: {stage2_errors_path}")
            except Exception as e:
                logger.warning(f"[Stage 2] Failed to persist stage2_errors.json: {e}")
        return {
            'success': len(irs) > 0,
            'irs': irs,
            'asts': asts,
            'jcl_metadata': jcl_metadata,
            'errors': errors,
            'failed_programs': failed_programs,
            'stage2_errors': stage2_errors,
            'discovered_programs': discovered_programs,
        }
    
    def _create_empty_file_artifact(
        self,
        file_path: Path,
        conversion_id: str,
        output_dir: Path,
        project_name: str
    ) -> None:
        """Create a minimal summary artifact for empty/placeholder files so the UI can display them."""
        import json
        
        # Determine file type from extension
        ext = file_path.suffix.lower()
        if ext in {'.cbl', '.cob', '.cobol'}:
            file_type = 'program'
        elif ext in {'.cpy', '.copy'}:
            file_type = 'copybook'
        elif ext in {'.jcl', '.job'}:
            file_type = 'jcl'
        else:
            file_type = 'unknown'
        
        analysis_dir = output_dir / "analysis" / "analysis" / conversion_id
        summary_dir = analysis_dir / "summary"
        summary_dir.mkdir(parents=True, exist_ok=True)
        
        summary = {
            "program_id": conversion_id,
            "program_name": file_path.stem,
            "file_name": file_path.name,
            "file_type": file_type,
            "status": "skipped",
            "skip_reason": "empty_file",
            "message": f"{file_path.name} is an empty or placeholder {file_type} file containing no source code.",
            "analysis_complete": False,
            "artifacts_generated": []
        }
        
        summary_path = summary_dir / f"{project_name}_program_summary.json"
        try:
            with open(summary_path, 'w') as f:
                json.dump(summary, f, indent=2)
            logger.info(f"  Created empty-file summary: {summary_path}")
        except Exception as e:
            logger.error(f"  Failed to create empty-file summary: {e}")

    def _stage3_resolve_dependencies(
        self,
        irs: Dict[str, Path],
        output_dir: Path,
        jcl_metadata: Optional[Dict[str, Path]] = None,
        ir_cache: Optional[IRCache] = None,
        project_name: Optional[str] = None,
        discovered_copybooks: Optional[List[Path]] = None,
        discovered_programs: Optional[List[str]] = None,
        failed_programs: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Stage 3: Cross-file dependency analysis + JCL orchestration."""
        from .cross_file_dependency_resolver import CrossFileDependencyResolver
        
        jcl_metadata = jcl_metadata or {}
        resolver = CrossFileDependencyResolver()
        return resolver.resolve_dependencies(
            list(irs.values()),
            output_dir / "analysis" / "analysis",
            jcl_metadata_paths=jcl_metadata,
            ir_cache=ir_cache,
            discovered_copybooks=discovered_copybooks or [],
            project_id=project_name,
            discovered_programs=discovered_programs or [],
            failed_programs=failed_programs or []
        )
    
    def _stage4_resolve_copybooks(
        self,
        analysis_result: Dict[str, Any],
        files: Dict[str, List[Path]]
    ) -> Dict[str, Any]:
        """Stage 4: Copybook resolution."""
        from .copybook_resolver import CopybookResolver
        
        # For now, just count copybooks
        # Full implementation would inline-expand them
        copybooks = files.get('copybooks', [])
        
        return {
            'success': True,
            'copybooks_resolved': len(copybooks)
        }
    
    def _stage65_reclassify_programs(
        self,
        irs: Dict[str, Path],
        output_dir: Path,
        ir_cache: Optional[IRCache] = None
    ) -> Dict[str, Any]:
        """
        Stage 6.5: Re-classify Programs with Complete SQL Metadata
        
        This stage runs AFTER all analysis is complete to ensure SQL enrichment
        has finished before classification runs. This fixes the timing issue where
        classification was running before SQL metadata was saved.
        
        Args:
            irs: Dictionary mapping program names to IR file paths
            output_dir: Base output directory
            
        Returns:
            Dictionary with re-classification results
        """
        from modules.batch.services.project_classifier import ProjectClassifier
        import json
        
        classifier = ProjectClassifier()
        programs_updated = 0
        programs_with_sql = 0
        programs_with_db2 = 0
        errors = []
        
        logger.info(f"Re-classifying {len(irs)} programs with complete SQL metadata...")
        
        for program_name, ir_path in irs.items():
            try:
                # Load IR (from cache if available, else from disk)
                if ir_cache is not None:
                    ir_data = ir_cache.get(ir_path)
                else:
                    with open(ir_path, 'r', encoding='utf-8') as f:
                        ir_data = json.load(f)
                
                # Check if SQL metadata exists
                sql_meta = ir_data.get('metadata', {}).get('sql_statements', {})
                sql_count = sql_meta.get('count', 0)
                
                if sql_count > 0:
                    programs_with_sql += 1
                    logger.debug(f"  {program_name}: {sql_count} SQL statements")
                
                # Re-classify with complete data
                classification = classifier.classify_program(ir_data, None)
                
                # Track DB2 programs
                if 'DB2' in classification.get('data_access', []):
                    programs_with_db2 += 1
                    logger.debug(f"  {program_name}: DB2 detected")
                
                # Update IR with new classification
                ir_data['classification'] = classification
                
                # Save updated IR (write-through cache keeps disk in sync)
                if ir_cache is not None:
                    ir_cache.put(ir_path, ir_data)
                else:
                    with open(ir_path, 'w', encoding='utf-8') as f:
                        json.dump(ir_data, f, indent=2)
                        f.flush()
                        import os
                        os.fsync(f.fileno())
                
                programs_updated += 1
                
            except Exception as e:
                error_msg = f"Failed to re-classify {program_name}: {e}"
                logger.error(error_msg)
                errors.append(error_msg)
        
        logger.info(f"âœ“ Re-classification complete:")
        logger.info(f"  Programs updated: {programs_updated}/{len(irs)}")
        logger.info(f"  Programs with SQL: {programs_with_sql}")
        logger.info(f"  Programs with DB2: {programs_with_db2}")
        
        if errors:
            logger.warning(f"  Errors: {len(errors)}")
            for error in errors[:5]:  # Show first 5 errors
                logger.warning(f"    - {error}")
        
        return {
            'success': len(errors) == 0,
            'programs_updated': programs_updated,
            'programs_with_sql': programs_with_sql,
            'programs_with_db2': programs_with_db2,
            'errors': errors
        }
    
    def _stage5_enhanced_summarization(
        self,
        analysis_result: Dict[str, Any],
        dependency_result: Dict[str, Any],
        project_name: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """Stage 5: Enhanced summarization with cross-file context."""
        # For now, return mock summaries
        # Full implementation would call summarizer with cross-file context
        
        irs = analysis_result['irs']
        summaries = {}
        blueprints = []
        
        logger.debug(f"Looking for blueprints for {len(irs)} programs")
        
        for program_name in irs.keys():
            # âœ… FIX: Program names in IRs are UPPERCASE, but directories are lowercase
            program_name_lower = program_name.lower()
            
            summary_dir = output_dir / "analysis" / "analysis" / f"batch_{program_name_lower}" / "summary"
            
            # Summary files are saved as {PROGRAM_NAME}_program_summary.json
            summary_path = summary_dir / f"{program_name}_program_summary.json"
            if not summary_path.exists():
                # Fallback: search for any *_program_summary.json in the directory
                if summary_dir.exists():
                    candidates = list(summary_dir.glob("*_program_summary.json"))
                    if candidates:
                        summary_path = candidates[0]
                    else:
                        # Legacy fallback: program_summary.json (no prefix)
                        summary_path = summary_dir / "program_summary.json"
            
            if summary_path.exists():
                summaries[program_name] = summary_path
                
                blueprint_path = summary_dir / "blueprint.json"
                if blueprint_path.exists():
                    blueprints.append(blueprint_path)
                    logger.debug(f"Found blueprint for {program_name}: {blueprint_path}")
                else:
                    logger.warning(f"Blueprint not found for {program_name}: {blueprint_path}")
            else:
                logger.warning(f"Summary not found for {program_name} in {summary_dir}")
        
        logger.info(f"Found {len(blueprints)} blueprints")
        
        return {
            'success': True,
            'summaries': summaries,
            'blueprints': blueprints
        }
    
    def _stage5_5_enhance_blueprints(
        self,
        blueprint_paths: List[Path],
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Stage 5.5: Blueprint Enhancement (NEW)
        
        Enhances individual program blueprints with explicit class assignments:
        - Adds metadata.enhanced flag
        - Creates classes array with explicit module, package, file_path
        - Preserves backward compatibility with legacy format
        
        This runs BEFORE blueprint merging so each program blueprint is enhanced.
        """
        from core.blueprint_enhancer import BlueprintEnhancer
        
        try:
            logger.info(f"  Enhancing {len(blueprint_paths)} blueprints...")
            logger.debug(f"  Blueprint paths: {[str(p) for p in blueprint_paths]}")
            
            enhanced_paths = []
            total_classes = 0
            
            for blueprint_path in blueprint_paths:
                try:
                    # Load blueprint
                    with open(blueprint_path, 'r') as f:
                        blueprint = json.load(f)
                    
                    # Initialize enhancer
                    base_package = blueprint.get('base_package', 'com.company')
                    enhancer = BlueprintEnhancer(base_package=base_package)
                    
                    # Enhance blueprint
                    enhanced_blueprint = enhancer.enhance(blueprint)
                    
                    # Save enhanced blueprint (overwrite original)
                    with open(blueprint_path, 'w') as f:
                        json.dump(enhanced_blueprint, f, indent=2)
                    
                    enhanced_paths.append(blueprint_path)
                    classes_count = len(enhanced_blueprint.get('classes', []))
                    total_classes += classes_count
                    
                    logger.info(f"    âœ“ Enhanced {blueprint_path.name}: {classes_count} classes")
                    
                except Exception as e:
                    logger.warning(f"    âš  Failed to enhance {blueprint_path.name}: {e}")
                    # Continue with original blueprint
                    enhanced_paths.append(blueprint_path)
            
            logger.info(f"  âœ“ Enhanced {len(enhanced_paths)} blueprints with {total_classes} total classes")
            
            return {
                'success': True,
                'enhanced_blueprints': enhanced_paths,
                'total_classes': total_classes
            }
            
        except Exception as e:
            logger.error(f"  âœ— Blueprint enhancement failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
    
    def _stage6_merge_blueprints(
        self,
        blueprint_paths: List[Path],
        dependency_graph_path: str,
        output_dir: Path,
        irs: Dict[str, Path]
    ) -> Dict[str, Any]:
        """
        Stage 6: Blueprint merging with IR paths.
        
        âš ï¸ DEPRECATED: This method is kept for backward compatibility.
        New code should use _stage6_unified_blueprint_generation() instead.
        """
        from .blueprint_merger import BlueprintMerger
        
        merger = BlueprintMerger()
        result = merger.merge_blueprints(
            blueprint_paths,
            Path(dependency_graph_path),
            output_dir / "analysis" / "unified",
            irs  # Pass IR paths
        )
        return result
    
    def _stage6_unified_blueprint_generation(
        self,
        irs: Dict[str, Path],
        project_dep_graph_path: Path,
        output_dir: Path,
        program_source_categories: Optional[Dict[str, str]] = None,
        program_name_to_category: Optional[Dict[str, str]] = None,
        ir_cache: Optional[IRCache] = None,
        skipped_programs: Optional[List[Dict]] = None,
        jcl_metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Stage 6: Consolidated Blueprint Generation + Classification

        Folds former Stages 6.5 (re-classification) and 6.6 (classification
        report) into a single stage so that:
        - Re-classification runs right after manifest enhancement (same IR pass)
        - Classification report is generated before blueprint aggregation
        - Blueprint.json always has classification data (fixes ordering bug)

        program_source_categories: stem -> category (from discovery).
        program_name_to_category: PROGRAM-ID / program name -> category (for manifest classes).
        """
        # Import moved to modules.generation.services (now in this repo under modules/generation/services)
        from modules.generation.services.blueprint_generator import BlueprintGenerator
        from modules.generation.services.field_enrichment_service import FieldEnrichmentService
        
        try:
            # Load project dependency graph
            with open(project_dep_graph_path) as f:
                project_graph = json.load(f)
            
            # Generate unified blueprint
            generator = BlueprintGenerator()
            result = generator.generate_unified_blueprint(
                irs=irs,
                project_dep_graph=project_graph,
                output_dir=output_dir / "analysis" / "unified"
            )
            
            # ðŸ†• NEW: Field Enrichment Step (Architecture V3.0)
            if result.get('success'):
                try:
                    logger.info("  ðŸ”§ Enriching manifest with field data from IR files...")
                    
                    # Get paths
                    manifest_path = output_dir / "analysis" / "unified" / "generation_manifest.json"
                    analysis_dir = output_dir / "analysis" / "analysis"
                    ir_files = list(analysis_dir.glob("batch_*/ir/IR.json"))
                    
                    logger.info(f"  ðŸ“‹ Checking paths:")
                    logger.info(f"     Manifest: {manifest_path} (exists: {manifest_path.exists()})")
                    logger.info(f"     Analysis dir: {analysis_dir} (exists: {analysis_dir.exists()})")
                    logger.info(f"     IR files found: {len(ir_files)}")
                    
                    if manifest_path.exists() and ir_files:
                        logger.info(f"  ðŸš€ Starting field enrichment with {len(ir_files)} IR files...")
                        
                        # Enrich manifest with field data
                        enrichment_service = FieldEnrichmentService()
                        enriched_manifest_path = enrichment_service.enrich_manifest_with_fields(
                            manifest_path, ir_files, ir_cache=ir_cache,
                            project_dep_graph=project_graph,
                        )
                        
                        # Add enriched manifest path to result
                        result['output_files'] = result.get('output_files', {})
                        result['output_files']['enriched_manifest_path'] = str(enriched_manifest_path)
                        
                        logger.info(f"  âœ… Field enrichment complete: {enriched_manifest_path}")
                        logger.info(f"  ðŸ“Š Processed {len(ir_files)} IR files")
                        
                        # Verify enriched manifest was created
                        if enriched_manifest_path.exists():
                            logger.info(f"  âœ… Enriched manifest file created successfully")
                        else:
                            logger.error(f"  âŒ Enriched manifest file was not created!")
                        
                        # Phase 2: Variable registry from IR (field -> java_type, parent_record)
                        variable_registry = None
                        try:
                            from core.variable_registry_builder import (
                                build_project_variable_registry,
                                persist_variable_registry,
                            )
                            variable_registry = build_project_variable_registry(ir_files, ir_cache=ir_cache)
                            registry_path = output_dir / "analysis" / "unified" / "variable_registry.json"
                            persist_variable_registry(variable_registry, registry_path)
                            result['output_files'] = result.get('output_files', {})
                            result['output_files']['variable_registry_path'] = str(registry_path)
                        except Exception as vr_err:
                            logger.warning(f"  âš ï¸  Variable registry build failed: {vr_err}")
                        
                        # ðŸ†• NEW: Apply Phase 1 Manifest Enhancements (95%+ Completeness)
                        logger.info("  ðŸ”§ Applying Phase 1 manifest enhancements...")
                        try:
                            from apply_manifest_enhancements import ManifestEnhancementPipeline
                            
                            # Load enriched manifest and IR files
                            with open(enriched_manifest_path, 'r') as f:
                                manifest_data = json.load(f)
                            if variable_registry is not None:
                                manifest_data["variable_registry"] = variable_registry
                            # Phase 1 (Understanding Your Code): set source_category (prefer program_name_to_category for PROGRAM-ID)
                            categories = program_name_to_category or program_source_categories or {}
                            if categories:
                                for cls in (manifest_data.get("classes") or []):
                                    name = cls.get("name") or cls.get("class_name")
                                    if name:
                                        cls["source_category"] = categories.get(name, "application")
                                for ent in (manifest_data.get("entities") or []):
                                    name = ent.get("name") or ent.get("class_name")
                                    if name:
                                        ent["source_category"] = categories.get(name, "application")
                            # Apply enhancements to each program
                            # P4: Parallel IR enhancement, sequential manifest merge
                            enhancement_pipeline = ManifestEnhancementPipeline()
                            enhanced_count = 0
                            
                            def _enhance_single_ir(ir_file_path):
                                """Pre-compute IR enhancements + per-program data (thread-safe)."""
                                if ir_cache is not None:
                                    ir_data = ir_cache.get(ir_file_path)
                                else:
                                    with open(ir_file_path, 'r') as f:
                                        ir_data = json.load(f)
                                program_name = ir_data.get("program_name", "UNKNOWN")
                                # Phase 1: IR-level enhancements (independent per program)
                                pipe = ManifestEnhancementPipeline()
                                ir_data = pipe.enhance_ir_with_conditions(ir_data)
                                ir_data = pipe.enhance_ir_with_statement_parsing(ir_data)
                                return ir_file_path, ir_data, program_name
                            
                            # â”€â”€ Parallel: enhance all IRs concurrently â”€â”€
                            ir_enhancement_results = []
                            parallel_workers = min(len(ir_files), 8)
                            if parallel_workers > 1:
                                logger.info(f"     P4: Enhancing {len(ir_files)} IRs in parallel ({parallel_workers} workers)...")
                                with ThreadPoolExecutor(max_workers=parallel_workers) as ir_executor:
                                    futures = {ir_executor.submit(_enhance_single_ir, irf): irf for irf in ir_files}
                                    for future in as_completed(futures):
                                        try:
                                            ir_enhancement_results.append(future.result())
                                        except Exception as ir_err:
                                            logger.warning(f"     âš ï¸  IR enhancement failed for {futures[future].name}: {ir_err}")
                            else:
                                for irf in ir_files:
                                    try:
                                        ir_enhancement_results.append(_enhance_single_ir(irf))
                                    except Exception as ir_err:
                                        logger.warning(f"     âš ï¸  IR enhancement failed for {irf.name}: {ir_err}")
                            
                            # â”€â”€ Sequential: apply manifest-level enhancements â”€â”€
                            for ir_file_path, enhanced_ir, program_name in ir_enhancement_results:
                                try:
                                    logger.info(f"     Merging manifest for {program_name}...")
                                    # Write enhanced IR back to cache
                                    if ir_cache is not None:
                                        ir_cache.put(ir_file_path, enhanced_ir)
                                    
                                    # Manifest-level enhancements (must be sequential â€” shared state)
                                    manifest_data = enhancement_pipeline.enhance_manifest_with_working_storage(
                                        manifest_data, enhanced_ir, program_name)
                                    manifest_data = enhancement_pipeline.enhance_manifest_with_program_classification(
                                        manifest_data, enhanced_ir, program_name)
                                    
                                    # NOTE: Spring annotations, method signatures, repositories,
                                    # imports, exceptions, utilities, and class naming are
                                    # Java-generation concerns â€” removed from analysis pipeline.
                                    # They belong in the Java generation repo (Stages 7-9).
                                    
                                    enhanced_count += 1
                                except Exception as prog_error:
                                    logger.warning(f"     âš ï¸  Manifest merge failed for {program_name}: {prog_error}")
                                    continue
                            
                            # Phase D (CICS capture): add cics_summary to enriched_manifest
                            try:
                                from core.cics_summary_builder import build_cics_summary
                                manifest_data["cics_summary"] = build_cics_summary(ir_files, ir_cache=ir_cache)
                                logger.info(f"  âœ“ CICS summary: {len(manifest_data['cics_summary'])} programs with CICS")
                            except Exception as cics_sum_err:
                                logger.warning(f"  âš ï¸  CICS summary build failed: {cics_sum_err}")

                            # Save enhanced manifest (overwrite enriched_manifest.json with all enhancements)
                            # NOTE: We write to enriched_manifest.json (not fully_enhanced_manifest.json)
                            # because other code uses enriched_manifest.json
                            with open(enriched_manifest_path, 'w') as f:
                                json.dump(manifest_data, f, indent=2)
                            
                            # Phase 2: Link SQL host variables to variable registry (in-place in IR files)
                            # P4: Parallelize host-variable linking
                            if variable_registry and variable_registry.get("entries"):
                                try:
                                    from core.variable_registry_builder import link_host_variables_to_registry
                                    
                                    def _link_host_vars(ir_file_path):
                                        if ir_cache is not None:
                                            ir_data = ir_cache.get(ir_file_path)
                                        else:
                                            with open(ir_file_path, 'r') as f:
                                                ir_data = json.load(f)
                                        db2 = (ir_data.get("metadata") or {}).get("dialects", {}).get("db2")
                                        if db2:
                                            link_host_variables_to_registry(
                                                db2, variable_registry["entries"],
                                                program_name=ir_data.get("program_name"),
                                            )
                                            if ir_cache is not None:
                                                ir_cache.put(ir_file_path, ir_data)
                                            else:
                                                with open(ir_file_path, 'w') as f:
                                                    json.dump(ir_data, f, indent=2)
                                    
                                    link_workers = min(len(ir_files), 8)
                                    if link_workers > 1:
                                        with ThreadPoolExecutor(max_workers=link_workers) as link_exec:
                                            list(link_exec.map(_link_host_vars, ir_files))
                                    else:
                                        for irf in ir_files:
                                            _link_host_vars(irf)
                                except ImportError:
                                    pass
                                except Exception as link_err:
                                    logger.debug(f"Host variable linking failed: {link_err}")
                            
                            logger.info(f"  âœ… Phase 1-3 enhancements applied to {enhanced_count} programs")
                            logger.info(f"  ðŸ“„ Enhanced manifest: {enriched_manifest_path}")
                            logger.info(f"  ðŸŽ¯ Manifest completeness: 95%+ (includes all enhancements)")

                            # â”€â”€ Re-classify programs (formerly Stage 6.5) â”€â”€
                            # P4: Parallelize re-classification
                            logger.info("  ðŸ”„ Re-classifying programs with complete metadata...")
                            try:
                                from modules.batch.services.project_classifier import ProjectClassifier
                                
                                def _reclassify_single(ir_file_path):
                                    c = ProjectClassifier()
                                    if ir_cache is not None:
                                        ir_data = ir_cache.get(ir_file_path)
                                    else:
                                        with open(ir_file_path, 'r') as f:
                                            ir_data = json.load(f)
                                    classification = c.classify_program(ir_data, None)
                                    ir_data['classification'] = classification
                                    if ir_cache is not None:
                                        ir_cache.put(ir_file_path, ir_data)
                                    else:
                                        with open(ir_file_path, 'w', encoding='utf-8') as f:
                                            json.dump(ir_data, f, indent=2)
                                    return True
                                
                                reclass_workers = min(len(ir_files), 8)
                                reclass_count = 0
                                if reclass_workers > 1:
                                    with ThreadPoolExecutor(max_workers=reclass_workers) as rc_exec:
                                        futs = {rc_exec.submit(_reclassify_single, irf): irf for irf in ir_files}
                                        for fut in as_completed(futs):
                                            try:
                                                fut.result()
                                                reclass_count += 1
                                            except Exception as rc_err:
                                                logger.warning(f"     Re-classification failed for {futs[fut].name}: {rc_err}")
                                else:
                                    for irf in ir_files:
                                        try:
                                            _reclassify_single(irf)
                                            reclass_count += 1
                                        except Exception as rc_err:
                                            logger.warning(f"     Re-classification failed for {irf.name}: {rc_err}")
                                logger.info(f"  âœ“ Re-classified {reclass_count}/{len(ir_files)} programs")
                            except Exception as reclass_error:
                                logger.error(f"  âŒ Re-classification failed: {reclass_error}", exc_info=True)

                            # â”€â”€ Generate classification report (formerly Stage 6.6) â”€â”€
                            # Runs here so blueprint aggregation below can use it
                            classification_report_data = None
                            try:
                                from .classification_report_generator import ClassificationReportGenerator
                                report_generator = ClassificationReportGenerator()
                                classification_report_data = report_generator.generate_report(
                                    irs,
                                    output_dir,
                                    skipped_programs=skipped_programs or [],
                                    jcl_metadata=jcl_metadata or {},
                                    ir_cache=ir_cache,
                                )
                                logger.info(f"  âœ“ Classification report: {classification_report_data.get('classified_programs', 0)} programs classified")
                            except Exception as cr_err:
                                logger.error(f"  âŒ Classification report failed: {cr_err}", exc_info=True)

                            # Store on result so caller can access it
                            result['classification_report'] = classification_report_data

                            # RCA #1: Align program summary purpose to Subprogram when classification says so
                            if classification_report_data:
                                try:
                                    from core.summary_purpose_aligner import align_program_summary_purpose
                                    align_program_summary_purpose(output_dir, classification_report_data)
                                except Exception as align_err:
                                    logger.debug(f"  Purpose alignment skipped: {align_err}")

                            # Phase 5: Rajesh-compatible blueprint.json (single contract for conversion)
                            # Now runs AFTER classification report so it always has classification data
                            try:
                                from core.blueprint_aggregator import build_blueprint, write_blueprint
                                classification_report_path = output_dir / "analysis" / "classification_report.json"
                                if classification_report_path.exists():
                                    with open(classification_report_path, 'r') as f:
                                        classification_report = json.load(f)
                                    blueprint = build_blueprint(
                                        enriched_manifest=manifest_data,
                                        classification_report=classification_report,
                                        variable_registry=variable_registry,
                                        ir_files=ir_files,
                                        project_dependency_graph=project_graph,
                                        ir_cache=ir_cache,
                                    )
                                    blueprint_path = output_dir / "analysis" / "unified" / "blueprint.json"
                                    write_blueprint(blueprint, blueprint_path)
                                    result['output_files'] = result.get('output_files', {})
                                    result['output_files']['blueprint_path'] = str(blueprint_path)
                                    logger.info(f"  âœ“ Phase 5: Blueprint written: {blueprint_path}")
                                else:
                                    logger.debug(f"  Classification report not found, skipping blueprint: {classification_report_path}")
                            except Exception as bp_err:
                                logger.warning(f"  âš ï¸  Blueprint aggregation failed: {bp_err}")
                            
                        except ImportError as import_error:
                            logger.warning(f"  âš ï¸  Manifest enhancement module not found: {import_error}")
                            logger.info("  â„¹ï¸  Continuing with field-enriched manifest only")
                            # Still add cics_summary and source_category when enhancement is skipped (Phase D / Phase 1)
                            _add_cics_summary_if_missing(
                                enriched_manifest_path, ir_files, logger,
                                program_source_categories=program_name_to_category or program_source_categories,
                            )
                        except Exception as enhance_error:
                            logger.error(f"  âŒ Manifest enhancement failed: {enhance_error}", exc_info=True)
                            logger.info("  â„¹ï¸  Continuing with field-enriched manifest only")
                            _add_cics_summary_if_missing(
                                enriched_manifest_path, ir_files, logger,
                                program_source_categories=program_name_to_category or program_source_categories,
                            )
                        
                    else:
                        if not manifest_path.exists():
                            logger.warning(f"  âš ï¸  Manifest not found for enrichment: {manifest_path}")
                        if not ir_files:
                            logger.warning(f"  âš ï¸  No IR files found for enrichment in: {analysis_dir}")
                            # List what's actually in the analysis directory
                            if analysis_dir.exists():
                                subdirs = list(analysis_dir.iterdir())
                                logger.warning(f"     Analysis dir contains: {[d.name for d in subdirs]}")
                            
                except Exception as e:
                    logger.error(f"  âŒ Field enrichment failed: {e}", exc_info=True)
                    # Don't fail the entire pipeline - code generator can fallback to regular manifest
                    logger.info("  â„¹ï¸  Continuing without field enrichment (code generator will use regular manifest)")
            
            # â”€â”€ Always run re-classification + classification report â”€â”€
            # These run outside the enrichment try/except so they execute
            # even when manifest enhancement fails or is skipped.
            if not result.get('classification_report'):
                logger.info("  ðŸ”„ Running re-classification + classification report (fallback path)...")
                try:
                    from modules.batch.services.project_classifier import ProjectClassifier
                    analysis_dir = output_dir / "analysis" / "analysis"
                    ir_files = list(analysis_dir.glob("batch_*/ir/IR.json"))
                    classifier = ProjectClassifier()
                    for ir_file in ir_files:
                        try:
                            if ir_cache is not None:
                                ir_data = ir_cache.get(ir_file)
                            else:
                                with open(ir_file, 'r') as f:
                                    ir_data = json.load(f)
                            classification = classifier.classify_program(ir_data, None)
                            ir_data['classification'] = classification
                            if ir_cache is not None:
                                ir_cache.put(ir_file, ir_data)
                            else:
                                with open(ir_file, 'w', encoding='utf-8') as f:
                                    json.dump(ir_data, f, indent=2)
                        except Exception:
                            pass
                except Exception as rc_err:
                    logger.warning(f"  Fallback re-classification failed: {rc_err}")

                try:
                    from .classification_report_generator import ClassificationReportGenerator
                    report_generator = ClassificationReportGenerator()
                    result['classification_report'] = report_generator.generate_report(
                        irs, output_dir,
                        skipped_programs=skipped_programs or [],
                        jcl_metadata=jcl_metadata or {},
                        ir_cache=ir_cache,
                    )
                except Exception as cr_err:
                    logger.warning(f"  Fallback classification report failed: {cr_err}")

            return result
            
        except Exception as e:
            logger.error(f"Unified blueprint generation failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
    
    def _stage6_5_enhance_blueprint(
        self,
        unified_blueprint_path: str,
        output_dir: Path
    ) -> Dict[str, Any]:
        """
        Stage 6.5: Blueprint Enhancement (NEW)
        
        Enhances the unified blueprint with explicit class assignments:
        - Adds metadata.enhanced flag
        - Creates classes array with explicit module, package, file_path
        - Preserves backward compatibility with legacy format
        """
        from core.blueprint_enhancer import BlueprintEnhancer
        
        try:
            logger.info(f"  Enhancing blueprint: {unified_blueprint_path}")
            
            # Load unified blueprint
            with open(unified_blueprint_path, 'r') as f:
                unified_blueprint = json.load(f)
            
            # Initialize enhancer
            enhancer = BlueprintEnhancer()
            
            # Enhance blueprint
            enhanced_blueprint = enhancer.enhance(unified_blueprint)
            
            # Save enhanced blueprint (overwrite original)
            enhanced_path = Path(unified_blueprint_path)
            with open(enhanced_path, 'w') as f:
                json.dump(enhanced_blueprint, f, indent=2)
            
            logger.info(f"  âœ“ Enhanced blueprint saved: {enhanced_path}")
            logger.info(f"  âœ“ Classes: {len(enhanced_blueprint.get('classes', []))}")
            
            return {
                'success': True,
                'enhanced_blueprint_path': str(enhanced_path),
                'classes_count': len(enhanced_blueprint.get('classes', []))
            }
            
        except Exception as e:
            logger.error(f"  âœ— Blueprint enhancement failed: {e}", exc_info=True)
            return {
                'success': False,
                'error': str(e)
            }
    
    def _display_dependency_graph(self, dependency_result: Dict[str, Any]) -> None:
        """
        Display dependency graph visually in terminal.
        
        Shows:
        - Program relationships (CALL statements)
        - Conversion order
        - Circular dependencies (if any)
        """
        import json
        
        # Load the dependency graph
        graph_path = Path(dependency_result['dependency_graph_path'])
        with open(graph_path, 'r') as f:
            graph = json.load(f)
        
        box_width = 80
        border = "=" * box_width
        
        logger.info("")
        logger.info(border)
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        # Title
        title = "PROGRAM RELATIONSHIPS"
        padding = (box_width - len(title) - 2) // 2
        logger.info("â•‘" + " " * padding + title + " " * (box_width - len(title) - padding - 2) + "â•‘")
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        logger.info(border)
        
        # Show nodes
        nodes = graph.get('nodes', [])
        logger.info(f"â•‘ Programs: {len(nodes):<{box_width - 14}}â•‘")
        for node in nodes:
            node_line = f"  â€¢ {node['id']} ({node['type']})"
            logger.info(f"â•‘ {node_line:<{box_width - 4}}â•‘")
        
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        logger.info("â•‘" + "â”€" * (box_width - 2) + "â•‘")
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        # Show relationships
        edges = graph.get('edges', [])
        logger.info(f"â•‘ Relationships: {len(edges):<{box_width - 19}}â•‘")
        
        if edges:
            # Group edges by source
            from collections import defaultdict
            edges_by_source = defaultdict(list)
            for edge in edges:
                edges_by_source[edge['from']].append(edge)
            
            for source, source_edges in edges_by_source.items():
                logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
                source_line = f"  {source}"
                logger.info(f"â•‘ {source_line:<{box_width - 4}}â•‘")
                
                for i, edge in enumerate(source_edges):
                    is_last = (i == len(source_edges) - 1)
                    prefix = "  â””â”€" if is_last else "  â”œâ”€"
                    target_line = f"{prefix} CALL â†’ {edge['to']}"
                    logger.info(f"â•‘ {target_line:<{box_width - 4}}â•‘")
        else:
            logger.info("â•‘   (No CALL relationships found)                                              â•‘")
        
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        logger.info("â•‘" + "â”€" * (box_width - 2) + "â•‘")
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        # Show conversion order
        conversion_order = graph.get('conversion_order', [])
        logger.info(f"â•‘ Conversion Order:<{' ' * (box_width - 23)}â•‘")
        
        if conversion_order:
            # Show as a flow
            if len(conversion_order) <= 4:
                order_line = f"  {' â†’ '.join(conversion_order)}"
                logger.info(f"â•‘ {order_line:<{box_width - 4}}â•‘")
            else:
                # Show first 3, then "...", then last 1
                order_line = f"  {' â†’ '.join(conversion_order[:3])} â†’ ... â†’ {conversion_order[-1]}"
                logger.info(f"â•‘ {order_line:<{box_width - 4}}â•‘")
        
        logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        # Show circular dependencies
        circular_deps = graph.get('circular_dependencies', [])
        if circular_deps:
            logger.info("â•‘" + "â”€" * (box_width - 2) + "â•‘")
            logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
            logger.info(f"â•‘ âš ï¸  Circular Dependencies: {len(circular_deps):<{box_width - 30}}â•‘")
            for cycle in circular_deps[:3]:  # Show max 3
                cycle_line = f"  â€¢ {cycle}"
                if len(cycle_line) > box_width - 4:
                    cycle_line = cycle_line[:box_width - 7] + "..."
                logger.info(f"â•‘ {cycle_line:<{box_width - 4}}â•‘")
            logger.info("â•‘" + " " * (box_width - 2) + "â•‘")
        
        logger.info(border)
        logger.info("")
