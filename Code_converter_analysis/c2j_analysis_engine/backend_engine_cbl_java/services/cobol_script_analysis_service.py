"""
COBOL Script Analysis Service
Wrapper around CobolScriptAnalyzer for service layer
"""
from typing import Dict, Any, List
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from core.cobol_script_analysis import CobolScriptAnalyzer


class CobolScriptAnalysisService:
    """Service wrapper for COBOL script analysis"""

    def __init__(self):
        """Initialize with core analyzer"""
        self.analyzer = CobolScriptAnalyzer()

    def analyze_script(self, top_level_blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyze COBOL script at script level
        
        Args:
            top_level_blocks: Blocks from extract_top_level_blocks_cobol()
            
        Returns:
            Complete script analysis dictionary
        """
        return self.analyzer.analyze_script_level(top_level_blocks)


# Public service function
def analyze_cobol_script_level(top_level_blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Generate script-level analysis for COBOL conversion
    
    Args:
        top_level_blocks: Blocks from extract_top_level_blocks_cobol()
        
    Returns:
        Complete script analysis dictionary
    """
    service = CobolScriptAnalysisService()
    return service.analyze_script(top_level_blocks)

