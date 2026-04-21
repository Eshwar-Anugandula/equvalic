"""
Classification Report Generator

Generates project-level classification summary from individual program IRs.
"""
from pathlib import Path
from typing import Dict, Any, List
import json
from collections import defaultdict
from utils.system_logging import SystemLogger

logger = SystemLogger("modules.batch.services.classification_report_generator")


class ClassificationReportGenerator:
    """Generates project-level classification summary"""
    
    def generate_report(self, irs: Dict[str, Path], output_dir: Path, 
                       skipped_programs: List[Dict] = None,
                       jcl_metadata: Dict[str, Path] = None,
                       ir_cache=None) -> Dict[str, Any]:
        """
        Generate classification summary for entire project.

        Enhanced to include JCL orchestration summary.

        Args:
            irs: Dictionary mapping program names to IR file paths
            output_dir: Output directory for report
            skipped_programs: List of programs skipped during analysis (empty files, etc.)
            jcl_metadata: Dictionary mapping JCL names to metadata file paths (NEW)

        Returns:
            Classification summary dictionary
        """
        skipped_programs = skipped_programs or []
        jcl_metadata = jcl_metadata or {}

        total_input_programs = len(irs) + len(skipped_programs)
        logger.info(f"Generating classification report for {len(irs)} analyzed + "
                   f"{len(skipped_programs)} skipped programs + {len(jcl_metadata)} JCL files")

        summary = {
            "total_programs": len(irs),
            "total_jcl_files": len(jcl_metadata),  # NEW
            "classification_summary": {
                "execution_environment": {},
                "data_access": {},
                "functional_role": {},
                "programming_model": {},
                "hybrid": {}
            },
            "programs_by_type": defaultdict(list),
            "programs_by_environment": defaultdict(list),
            "programs_by_data_access": defaultdict(list),
            "programs_by_role": defaultdict(list),
            "control_flow_patterns": {
                "batch_loops_by_program": {},
                "artifact_type_by_program": {},
                "batch_jobs": [],
            },
        }

        classified_count = 0
        unclassified_programs = []

        # Aggregate classifications from all IRs
        for program_name, ir_path in irs.items():
            try:
                if ir_cache is not None:
                    ir_data = ir_cache.get(ir_path)
                else:
                    with open(ir_path, 'r') as f:
                        ir_data = json.load(f)

                classification = ir_data.get('classification')

                if not classification:
                    unclassified_programs.append(program_name)
                    logger.warning(f"  Program {program_name} has no classification")
                    continue

                classified_count += 1

                # Count execution environments
                for env in classification.get('execution_environment', []):
                    summary['classification_summary']['execution_environment'][env] = \
                        summary['classification_summary']['execution_environment'].get(env, 0) + 1
                    summary['programs_by_environment'][env].append(program_name)

                # Count data access methods
                for access in classification.get('data_access', []):
                    summary['classification_summary']['data_access'][access] = \
                        summary['classification_summary']['data_access'].get(access, 0) + 1
                    summary['programs_by_data_access'][access].append(program_name)

                # Count functional roles
                role = classification.get('functional_role', 'Unknown')
                summary['classification_summary']['functional_role'][role] = \
                    summary['classification_summary']['functional_role'].get(role, 0) + 1
                summary['programs_by_role'][role].append(program_name)

                # Count programming models
                model = classification.get('programming_model', 'Unknown')
                summary['classification_summary']['programming_model'][model] = \
                    summary['classification_summary']['programming_model'].get(model, 0) + 1

                # Count hybrid patterns
                for hybrid in classification.get('hybrid', []):
                    summary['classification_summary']['hybrid'][hybrid] = \
                        summary['classification_summary']['hybrid'].get(hybrid, 0) + 1
                    summary['programs_by_type'][hybrid].append(program_name)

                # Phase 3: PERFORM-UNTIL batch pattern detection
                try:
                    from core.batch_pattern_detector import detect_batch_patterns
                    batch_result = detect_batch_patterns(ir_data)
                    if batch_result.get("batch_loops"):
                        summary["control_flow_patterns"]["batch_loops_by_program"][program_name] = batch_result["batch_loops"]
                    artifact_type = batch_result.get("artifact_type")
                    if artifact_type:
                        summary["control_flow_patterns"]["artifact_type_by_program"][program_name] = artifact_type
                    else:
                        # RCA #8: Batch programs without PERFORM UNTIL = single-run batch
                        envs = classification.get("execution_environment") or []
                        if "Batch" in envs:
                            summary["control_flow_patterns"]["artifact_type_by_program"][program_name] = "BATCH_SINGLE_RUN"
                    for job in batch_result.get("batch_jobs") or []:
                        job_with_program = dict(job)
                        job_with_program["program"] = program_name
                        summary["control_flow_patterns"]["batch_jobs"].append(job_with_program)
                except Exception as batch_err:
                    logger.debug(f"Batch pattern detection for {program_name}: {batch_err}")

            except Exception as e:
                logger.error(f"  Error processing {program_name}: {e}")
                unclassified_programs.append(program_name)

        # Convert defaultdicts to regular dicts for JSON serialization
        summary['programs_by_type'] = dict(summary['programs_by_type'])
        summary['programs_by_environment'] = dict(summary['programs_by_environment'])
        summary['programs_by_data_access'] = dict(summary['programs_by_data_access'])
        summary['programs_by_role'] = dict(summary['programs_by_role'])

        # Add metadata
        summary['classified_programs'] = classified_count
        summary['unclassified_programs'] = len(unclassified_programs)
        if unclassified_programs:
            summary['unclassified_program_list'] = unclassified_programs

        # Add skipped/empty programs so UI can display them
        if skipped_programs:
            summary['skipped_programs'] = skipped_programs
            summary['skipped_count'] = len(skipped_programs)
            summary['analyzed_programs'] = len(irs)
            # RCA #2: total_programs = analyzed programs only (exclude skipped copybooks from count)

        # NEW: Add JCL orchestration summary
        if jcl_metadata:
            jcl_summary = self._generate_jcl_summary(jcl_metadata)
            summary['jcl_orchestration'] = jcl_summary

        # Save report
        report_path = output_dir / "analysis" / "classification_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)

        with open(report_path, 'w') as f:
            json.dump(summary, f, indent=2)

        logger.info(f"✓ Classification report generated: {report_path}")
        logger.info(f"  Classified: {classified_count}/{len(irs)} programs")

        # Log summary
        self._log_summary(summary)

        return summary

    
    def _log_summary(self, summary: Dict[str, Any]):
        """Log classification summary to console"""
        logger.info("\n" + "="*60)
        logger.info("CLASSIFICATION SUMMARY")
        logger.info("="*60)
        
        logger.info(f"\nTotal Programs: {summary['total_programs']}")
        logger.info(f"Classified: {summary['classified_programs']}")
        logger.info(f"Unclassified: {summary['unclassified_programs']}")
        
        # Execution Environment
        env_summary = summary['classification_summary']['execution_environment']
        if env_summary:
            logger.info("\nExecution Environment:")
            for env, count in sorted(env_summary.items(), key=lambda x: x[1], reverse=True):
                logger.info(f"  {env}: {count}")
        
        # Data Access
        data_summary = summary['classification_summary']['data_access']
        if data_summary:
            logger.info("\nData Access:")
            for access, count in sorted(data_summary.items(), key=lambda x: x[1], reverse=True):
                logger.info(f"  {access}: {count}")
        
        # Functional Role
        role_summary = summary['classification_summary']['functional_role']
        if role_summary:
            logger.info("\nFunctional Role:")
            for role, count in sorted(role_summary.items(), key=lambda x: x[1], reverse=True):
                logger.info(f"  {role}: {count}")
        
        # Hybrid Patterns
        hybrid_summary = summary['classification_summary']['hybrid']
        if hybrid_summary:
            logger.info("\nHybrid Patterns:")
            for hybrid, count in sorted(hybrid_summary.items(), key=lambda x: x[1], reverse=True):
                logger.info(f"  {hybrid}: {count}")
        
        logger.info("="*60 + "\n")

    def _generate_jcl_summary(self, jcl_metadata: Dict[str, Path]) -> Dict[str, Any]:
        """
        Generate JCL orchestration summary.

        Args:
            jcl_metadata: Dictionary mapping JCL names to metadata file paths

        Returns:
            JCL orchestration summary with jcl_files[].step_count, program_count, etc.

        RCA-3 Field semantics:
            - step_count: Program invocations (PGM= + TSO DSN RUN PROGRAM). May exceed EXEC step count
              (e.g. 2 EXEC steps can yield 4 if each runs IKJEFT01 + DSN program).
            - program_count: Same as step_count per JCL file (len(programs_called)).
            - dataset_count: Number of DD statements (datasets) referenced.
        """
        jcl_files = []
        total_programs_orchestrated = set()
        total_datasets = 0

        for jcl_name, metadata_path in jcl_metadata.items():
            try:
                with open(metadata_path) as f:
                    metadata = json.load(f)

                programs_called = metadata.get('programs_called', [])
                datasets = metadata.get('datasets', [])

                # Track unique programs
                for prog in programs_called:
                    total_programs_orchestrated.add(prog['program'])

                total_datasets += len(datasets)

                jcl_files.append({
                    "jcl_name": jcl_name,
                    "job_name": metadata.get('job_name', 'UNKNOWN'),
                    "programs_called": [p['program'] for p in programs_called],
                    "program_count": len(programs_called),
                    "dataset_count": len(datasets),
                    "step_count": metadata.get('step_count', 0)
                })

            except Exception as e:
                logger.warning(f"Could not process JCL metadata for {jcl_name}: {e}")

        return {
            "total_jcl_files": len(jcl_metadata),
            "total_programs_orchestrated": len(total_programs_orchestrated),
            "total_datasets": total_datasets,
            "jcl_files": jcl_files
        }

