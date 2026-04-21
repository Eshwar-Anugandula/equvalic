#!/usr/bin/env python3
"""
Re-run summarizer for TSTVAL00 to generate missing summary/blueprint artifacts.
"""
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, 'backend_engine_cbl_java')

from modules.analysis.core.summarizer import ProgramSummarizer
from utils.system_logging import SystemLogger

logger = SystemLogger("rerun_tstval00")

def main():
    # Paths
    output_base = Path("/Users/raghav/Downloads/code_wiki_artifacts_aa53842d-4e4c-46a4-afef-1556323a9c9d")
    program_dir = output_base / "analysis" / "batch_TSTVAL00"
    source_file = Path("/Users/raghav/Downloads/COBOL-Legacy-Benchmark-Suite-main 2/src/programs/test/TSTVAL00.cbl")
    
    ir_path = program_dir / "ir" / "IR.json"
    dep_graph_path = program_dir / "ir" / "dependency_graph.json"
    summary_output_dir = program_dir / "summary"
    
    # Verify files exist
    if not ir_path.exists():
        logger.error(f"IR not found: {ir_path}")
        return False
    
    if not dep_graph_path.exists():
        logger.error(f"Dependency graph not found: {dep_graph_path}")
        return False
    
    if not source_file.exists():
        logger.error(f"Source file not found: {source_file}")
        return False
    
    # Read COBOL source
    with open(source_file, 'r', encoding='utf-8', errors='ignore') as f:
        cobol_code = f.read()
    
    logger.info("Re-running summarizer for TSTVAL00...")
    logger.info(f"  Source: {source_file}")
    logger.info(f"  IR: {ir_path}")
    logger.info(f"  Dependency graph: {dep_graph_path}")
    logger.info(f"  Output dir: {summary_output_dir}")
    
    # Create summarizer
    summarizer = ProgramSummarizer()
    
    # Run summarization
    try:
        result = summarizer.summarize(
            ir_path=ir_path,
            dependency_graph_path=dep_graph_path,
            cobol_code=cobol_code,
            output_dir=summary_output_dir,
            project_name="cobol-legacy-benchmark-suite-main_2",
            conversion_id="batch_TSTVAL00"
        )
        
        if result.get('success'):
            logger.info("✓ Summarization successful!")
            output_files = result.get('output_files', {})
            if output_files:
                logger.info("  Generated files:")
                for key, path in output_files.items():
                    logger.info(f"    {key}: {path}")
            return True
        else:
            error = result.get('error', 'Unknown error')
            logger.error(f"✗ Summarization failed: {error}")
            return False
            
    except Exception as e:
        logger.error(f"✗ Exception during summarization: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
