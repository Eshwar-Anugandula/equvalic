"""
Analytics Enhanced Conversion Service

Extends the existing CobolConversionService with enhanced analytics capabilities.
Maintains backward compatibility while adding comprehensive analytics integration.
"""

import logging
import time
from typing import Dict, Any, List, Optional
from pathlib import Path
import json

from .cobol_conversion_service import CobolConversionService

# Import analytics components with error handling
try:
    from ..core.analytics.analytics_integration import get_analytics_service, AnalyticsIntegrationService
    from ..core.analytics.models import AnalyticsResults, ConversionAnalytics
    from ..core.analytics.config import get_config
    ANALYTICS_IMPORTS_AVAILABLE = True
except ImportError:
    # Fallback for environments where analytics is not available
    get_analytics_service = None
    AnalyticsIntegrationService = None
    AnalyticsResults = None
    ConversionAnalytics = None
    get_config = None
    ANALYTICS_IMPORTS_AVAILABLE = False


class AnalyticsEnhancedConversionService(CobolConversionService):
    """
    Enhanced conversion service that integrates analytics with the existing pipeline.
    
    This service extends CobolConversionService to add analytics capabilities
    without breaking existing functionality. Analytics can be enabled/disabled
    via configuration.
    
    NOTE: This class is now deprecated as analytics integration has been moved
    directly into CobolConversionService. Use CobolConversionService with
    enable_analytics=True instead.
    """
    
    def __init__(self, output_dir: str = None, use_modular_architecture: bool = True, 
                 use_variable_registry: bool = True, enable_analytics: bool = True):
        """
        Initialize enhanced conversion service with analytics
        
        Args:
            output_dir: Output directory for conversion results
            use_modular_architecture: Use modular architecture if available
            use_variable_registry: Use Variable Registry for method signatures
            enable_analytics: Enable enhanced analytics processing
        """
        # Initialize parent conversion service with analytics enabled
        super().__init__(output_dir, use_modular_architecture, use_variable_registry, enable_analytics)
        
        # Log deprecation warning
        self.logger.warning("AnalyticsEnhancedConversionService is deprecated. "
                          "Use CobolConversionService with enable_analytics=True instead.")
    
    def run_conversion_pipeline_with_analytics(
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
        debug_dir: str = None,
        enable_analytics: Optional[bool] = None
    ) -> Dict[str, Any]:
        """
        Run conversion pipeline with enhanced analytics integration.
        
        This method is now deprecated as analytics integration has been moved
        directly into CobolConversionService.run_conversion_pipeline().
        
        Args:
            conversion_id: Unique conversion identifier
            cobol_script: COBOL source code
            script_path: Path to COBOL file
            idioms_path: Path to idioms mapping
            output_path: Output Java file path
            visualize_ast: Generate AST visualization
            debug_structure: Enable debug output
            project_dir: Project directory
            ast_json_path: AST JSON output path
            blocks_json_path: Blocks JSON output path
            ast_html_path: AST HTML output path
            debug_dir: Debug output directory
            enable_analytics: Override analytics enable/disable for this conversion
            
        Returns:
            Enhanced conversion results with analytics data
        """
        # Log deprecation warning
        self.logger.warning("run_conversion_pipeline_with_analytics is deprecated. "
                          "Use run_conversion_pipeline() directly - analytics is now integrated.")
        
        # Temporarily override analytics setting if requested
        original_analytics_enabled = self.analytics_enabled
        if enable_analytics is not None:
            if enable_analytics and not self.analytics_enabled:
                self.enable_analytics()
            elif not enable_analytics and self.analytics_enabled:
                self.disable_analytics()
        
        try:
            # Run the integrated conversion pipeline (now includes analytics)
            return self.run_conversion_pipeline(
                conversion_id=conversion_id,
                cobol_script=cobol_script,
                script_path=script_path,
                idioms_path=idioms_path,
                output_path=output_path,
                visualize_ast=visualize_ast,
                debug_structure=debug_structure,
                project_dir=project_dir,
                ast_json_path=ast_json_path,
                blocks_json_path=blocks_json_path,
                ast_html_path=ast_html_path,
                debug_dir=debug_dir
            )
        finally:
            # Restore original analytics setting
            if enable_analytics is not None:
                if original_analytics_enabled and not self.analytics_enabled:
                    self.enable_analytics()
                elif not original_analytics_enabled and self.analytics_enabled:
                    self.disable_analytics()