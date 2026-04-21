"""
COBOL Block Analysis Service
Similar to block_level_analysis_service.py for SAS
Uses LLM to analyze COBOL blocks semantically
"""
from typing import Dict, Any, List
# Import from local core module
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from core.conversion_aware_summarizer import ConversionAwareSummarizer


class CobolBlockAnalysisService:
    """Service wrapper for COBOL block analysis using LLM"""

    def __init__(self, rate_limit_delay: float = 0.05, max_workers: int = 5):
        """Initialize with core analyzer"""
        self.analyzer = ConversionAwareSummarizer(
            rate_limit_delay=rate_limit_delay,
            max_workers=max_workers
        )

    def analyze_conversion_blocks(
        self,
        context_blocks: List[Dict[str, Any]], 
        cobol_code: str,
        target_blocks: List[Dict[str, Any]]
    ) -> Dict[str, str]:
        """
        Analyze COBOL blocks for conversion
        
        Args:
            context_blocks: Context JSON blocks from build_context_from_cobol_ast()
            cobol_code: Complete COBOL source code
            target_blocks: Top-level blocks that will be converted
            
        Returns:
            Dictionary mapping block_number -> summary
        """
        return self.analyzer.generate_conversion_level_summaries(
            context_blocks=context_blocks,
            sas_code=cobol_code,  # Reuse same parameter name
            target_blocks=target_blocks
        )

    def decompose_large_block(
        self,
        context_blocks: List[Dict[str, Any]], 
        cobol_code: str,
        parent_block: Dict[str, Any],
        parent_number: str,
        target_level: int = 1
    ) -> Dict[str, str]:
        """
        On-demand decomposition for large blocks
        
        Args:
            context_blocks: Complete context JSON blocks
            cobol_code: Complete COBOL source code  
            parent_block: Parent block that exceeded token limits
            parent_number: Parent block number (e.g., "1")
            target_level: How many levels down to decompose
            
        Returns:
            Dictionary mapping child_block_number -> summary
        """
        return self.analyzer.generate_child_summaries_on_demand(
            context_blocks=context_blocks,
            sas_code=cobol_code,  # Reuse same parameter name
            parent_block=parent_block,
            parent_number=parent_number,
            target_level=target_level
        )


# Public service functions
def generate_cobol_conversion_level_summaries(
    context_blocks: List[Dict[str, Any]], 
    cobol_code: str,
    target_blocks: List[Dict[str, Any]],
    rate_limit_delay: float = 0.05,
    max_workers: int = 5
) -> Dict[str, str]:
    """
    Generate summaries for conversion-target level blocks
    
    Args:
        context_blocks: Context JSON blocks from build_context_from_cobol_ast()
        cobol_code: Complete COBOL source code
        target_blocks: Top-level blocks that will be converted
        rate_limit_delay: Delay between LLM requests
        max_workers: Number of parallel workers
        
    Returns:
        Dictionary mapping block_number -> summary
    """
    service = CobolBlockAnalysisService(rate_limit_delay=rate_limit_delay, max_workers=max_workers)
    return service.analyze_conversion_blocks(context_blocks, cobol_code, target_blocks)


def generate_cobol_child_summaries_on_demand(
    context_blocks: List[Dict[str, Any]], 
    cobol_code: str,
    parent_block: Dict[str, Any],
    parent_number: str,
    target_level: int = 1,
    rate_limit_delay: float = 0.05,
    max_workers: int = 5
) -> Dict[str, str]:
    """
    On-demand decomposition for large blocks
    
    Args:
        context_blocks: Complete context JSON blocks
        cobol_code: Complete COBOL source code
        parent_block: Parent block that exceeded token limits
        parent_number: Parent block number
        target_level: How many levels down to decompose
        rate_limit_delay: Delay between LLM requests
        max_workers: Number of parallel workers
        
    Returns:
        Dictionary mapping child_block_number -> summary
    """
    service = CobolBlockAnalysisService(rate_limit_delay=rate_limit_delay, max_workers=max_workers)
    return service.decompose_large_block(context_blocks, cobol_code, parent_block, parent_number, target_level)

