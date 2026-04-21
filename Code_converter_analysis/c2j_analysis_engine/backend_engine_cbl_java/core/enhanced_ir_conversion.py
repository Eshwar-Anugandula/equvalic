"""
Enhanced IR Conversion with Advanced Features

Extends the base IR conversion to integrate CICS, SQL, and REDEFINES processors.
This module acts as a bridge between the existing IR conversion pipeline and the
new advanced feature processors.
"""

from __future__ import annotations
from typing import Any, Dict, List, Optional, Tuple

from .ir_conversion import CobolIrBuilder
from ir_schema.models import IRProgram, IRDependencyGraph
from .advanced_processors import AdvancedProcessorRegistry
from .advanced_ir_models import EnhancedIRProgram
from utils.system_logging import SystemLogger

logger = SystemLogger("core.enhanced_ir_conversion")


class EnhancedCobolIrBuilder(CobolIrBuilder):
    """
    Enhanced IR builder that integrates advanced COBOL features.
    
    Extends the base CobolIrBuilder to process CICS, SQL, and REDEFINES
    constructs while maintaining compatibility with existing functionality.
    """
    
    def __init__(self):
        super().__init__()
        self.advanced_registry = AdvancedProcessorRegistry()
        self.advanced_features_found = False
    
    def build(self, ast_json: Dict[str, Any]) -> Tuple[EnhancedIRProgram, IRDependencyGraph]:
        """
        Build enhanced IR program with advanced features.
        
        Args:
            ast_json: COBOL AST in JSON format
            
        Returns:
            Tuple of (EnhancedIRProgram, IRDependencyGraph)
        """
        logger.info("Starting enhanced IR conversion with advanced features")
        
        # First, build the base IR using the parent class
        try:
            base_ir, dependency_graph = super().build(ast_json)
            logger.info(f"Base IR built successfully for program: {base_ir.program_name}")
        except Exception as e:
            logger.error(f"Error building base IR: {str(e)}")
            raise
        
        # Process advanced features
        try:
            self._process_advanced_features(ast_json)
            logger.info(f"Advanced features processing completed. Features found: {self.advanced_features_found}")
        except Exception as e:
            logger.error(f"Error processing advanced features: {str(e)}")
            # Continue with base IR if advanced processing fails
        
        # Generate enhanced IR program
        try:
            enhanced_ir = self.advanced_registry.generate_enhanced_ir(base_ir)
            enhanced_ir.metadata["conversion_timestamp"] = self._get_timestamp()
            enhanced_ir.metadata["advanced_features_processed"] = self.advanced_features_found
            
            logger.info(f"Enhanced IR generated with features: {enhanced_ir.enterprise_patterns}")
            return enhanced_ir, dependency_graph
            
        except Exception as e:
            logger.error(f"Error generating enhanced IR: {str(e)}")
            # Fallback to base IR wrapped in enhanced structure
            fallback_enhanced = EnhancedIRProgram(base_program=base_ir)
            return fallback_enhanced, dependency_graph
    
    def _process_advanced_features(self, ast_json: Dict[str, Any]):
        """Process AST for advanced COBOL features"""
        self.advanced_features_found = False
        
        # Recursively traverse AST to find advanced constructs
        self._traverse_ast_for_advanced_features(ast_json)
        
        # Log summary of found features
        cics_processor = self.advanced_registry.get_processor("cics")
        sql_processor = self.advanced_registry.get_processor("sql")
        redefines_processor = self.advanced_registry.get_processor("redefines")
        
        if cics_processor and cics_processor.cics_commands:
            logger.info(f"Found {len(cics_processor.cics_commands)} CICS commands")
            self.advanced_features_found = True
        
        if sql_processor and sql_processor.sql_statements:
            logger.info(f"Found {len(sql_processor.sql_statements)} SQL statements")
            self.advanced_features_found = True
        
        if redefines_processor and redefines_processor.redefines_groups:
            logger.info(f"Found {len(redefines_processor.redefines_groups)} REDEFINES groups")
            self.advanced_features_found = True
    
    def _traverse_ast_for_advanced_features(self, node: Dict[str, Any]):
        """Recursively traverse AST to find and process advanced features"""
        if not isinstance(node, dict):
            return
        
        # Process current node with advanced processors
        try:
            results = self.advanced_registry.process_node(node)
            if results:
                logger.debug(f"Processed advanced feature at line {node.get('startLine', 'unknown')}")
        except Exception as e:
            logger.warning(f"Error processing advanced feature: {str(e)}")
        
        # Recursively process children
        children = node.get("children", [])
        for child in children:
            self._traverse_ast_for_advanced_features(child)
    
    def _get_timestamp(self) -> str:
        """Get current timestamp for metadata"""
        from datetime import datetime
        return datetime.now().isoformat()


class AdvancedFeatureIntegrator:
    """
    Integrates advanced features into existing IR conversion pipeline.
    
    This class provides utilities to enhance existing IR programs with
    advanced features without requiring a complete rebuild.
    """
    
    def __init__(self):
        self.registry = AdvancedProcessorRegistry()
    
    def enhance_existing_ir(self, base_ir: IRProgram, ast_json: Dict[str, Any]) -> EnhancedIRProgram:
        """
        Enhance an existing IR program with advanced features.
        
        Args:
            base_ir: Existing IR program
            ast_json: Original AST for advanced feature extraction
            
        Returns:
            Enhanced IR program with advanced features
        """
        logger.info(f"Enhancing existing IR for program: {base_ir.program_name}")
        
        # Process AST for advanced features
        self._process_ast_for_features(ast_json)
        
        # Generate enhanced IR
        enhanced_ir = self.registry.generate_enhanced_ir(base_ir)
        enhanced_ir.metadata["enhancement_timestamp"] = self._get_timestamp()
        
        return enhanced_ir
    
    def _process_ast_for_features(self, ast_json: Dict[str, Any]):
        """Process AST to extract advanced features"""
        self._traverse_and_process(ast_json)
    
    def _traverse_and_process(self, node: Dict[str, Any]):
        """Traverse AST and process advanced features"""
        if not isinstance(node, dict):
            return
        
        # Process current node
        self.registry.process_node(node)
        
        # Process children
        for child in node.get("children", []):
            self._traverse_and_process(child)
    
    def _get_timestamp(self) -> str:
        """Get current timestamp"""
        from datetime import datetime
        return datetime.now().isoformat()


class AdvancedFeatureValidator:
    """
    Validates advanced features in enhanced IR programs.
    
    Provides validation methods to ensure advanced features are
    correctly processed and structured.
    """
    
    def __init__(self):
        self.validation_errors: List[Dict[str, Any]] = []
        self.validation_warnings: List[Dict[str, Any]] = []
    
    def validate_enhanced_ir(self, enhanced_ir: EnhancedIRProgram) -> bool:
        """
        Validate enhanced IR program for correctness.
        
        Args:
            enhanced_ir: Enhanced IR program to validate
            
        Returns:
            True if validation passes, False otherwise
        """
        self.validation_errors.clear()
        self.validation_warnings.clear()
        
        logger.info(f"Validating enhanced IR for program: {enhanced_ir.base_program.program_name}")
        
        # Validate base program
        if not self._validate_base_program(enhanced_ir.base_program):
            return False
        
        # Validate CICS features
        if enhanced_ir.uses_cics and enhanced_ir.cics_ir:
            if not self._validate_cics_ir(enhanced_ir.cics_ir):
                return False
        
        # Validate SQL features
        if enhanced_ir.uses_sql and enhanced_ir.sql_ir:
            if not self._validate_sql_ir(enhanced_ir.sql_ir):
                return False
        
        # Validate REDEFINES features
        if enhanced_ir.uses_complex_redefines and enhanced_ir.redefines_ir:
            if not self._validate_redefines_ir(enhanced_ir.redefines_ir):
                return False
        
        # Validate feature consistency
        if not self._validate_feature_consistency(enhanced_ir):
            return False
        
        logger.info(f"Enhanced IR validation completed. Errors: {len(self.validation_errors)}, Warnings: {len(self.validation_warnings)}")
        return len(self.validation_errors) == 0
    
    def _validate_base_program(self, base_program: IRProgram) -> bool:
        """Validate base IR program"""
        if not base_program.program_name:
            self._add_error("Base program must have a program name")
            return False
        
        return True
    
    def _validate_cics_ir(self, cics_ir) -> bool:
        """Validate CICS IR structure"""
        if not cics_ir.commands:
            self._add_warning("CICS IR has no commands")
            return True
        
        # Validate each command
        for i, command in enumerate(cics_ir.commands):
            if not command.command_type:
                self._add_error(f"CICS command {i} missing command type")
                return False
            
            if not command.parameters and command.command_type.value not in ["SYNCPOINT", "ROLLBACK", "RETURN"]:
                self._add_warning(f"CICS command {i} ({command.command_type.value}) has no parameters")
        
        return True
    
    def _validate_sql_ir(self, sql_ir) -> bool:
        """Validate SQL IR structure"""
        if not sql_ir.statements:
            self._add_warning("SQL IR has no statements")
            return True
        
        # Validate each statement
        for i, statement in enumerate(sql_ir.statements):
            if not statement.sql_type:
                self._add_error(f"SQL statement {i} missing SQL type")
                return False
            
            if not statement.sql_text:
                self._add_error(f"SQL statement {i} missing SQL text")
                return False
        
        return True
    
    def _validate_redefines_ir(self, redefines_ir) -> bool:
        """Validate REDEFINES IR structure"""
        if not redefines_ir.union_groups:
            self._add_warning("REDEFINES IR has no union groups")
            return True
        
        # Validate each group
        for i, group in enumerate(redefines_ir.union_groups):
            if not group.base_field:
                self._add_error(f"REDEFINES group {i} missing base field")
                return False
            
            if not group.redefined_fields:
                self._add_error(f"REDEFINES group {i} has no redefined fields")
                return False
        
        return True
    
    def _validate_feature_consistency(self, enhanced_ir: EnhancedIRProgram) -> bool:
        """Validate consistency between feature flags and actual features"""
        # Check CICS consistency
        if enhanced_ir.uses_cics:
            if not enhanced_ir.cics_ir or not enhanced_ir.cics_ir.commands:
                self._add_error("uses_cics is True but no CICS commands found")
                return False
        
        # Check SQL consistency
        if enhanced_ir.uses_sql:
            if not enhanced_ir.sql_ir or not enhanced_ir.sql_ir.statements:
                self._add_error("uses_sql is True but no SQL statements found")
                return False
        
        # Check REDEFINES consistency
        if enhanced_ir.uses_complex_redefines:
            if not enhanced_ir.redefines_ir or not enhanced_ir.redefines_ir.union_groups:
                self._add_error("uses_complex_redefines is True but no REDEFINES groups found")
                return False
        
        return True
    
    def _add_error(self, message: str):
        """Add validation error"""
        error = {"type": "error", "message": message}
        self.validation_errors.append(error)
        logger.error(f"Validation error: {message}")
    
    def _add_warning(self, message: str):
        """Add validation warning"""
        warning = {"type": "warning", "message": message}
        self.validation_warnings.append(warning)
        logger.warning(f"Validation warning: {message}")
    
    def get_validation_report(self) -> Dict[str, Any]:
        """Get validation report"""
        return {
            "errors": self.validation_errors,
            "warnings": self.validation_warnings,
            "error_count": len(self.validation_errors),
            "warning_count": len(self.validation_warnings),
            "passed": len(self.validation_errors) == 0
        }


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def build_enhanced_ir_from_ast(ast_json: Dict[str, Any]) -> Tuple[EnhancedIRProgram, IRDependencyGraph]:
    """
    Convenience function to build enhanced IR from AST.
    
    Args:
        ast_json: COBOL AST in JSON format
        
    Returns:
        Tuple of (EnhancedIRProgram, IRDependencyGraph)
    """
    builder = EnhancedCobolIrBuilder()
    return builder.build(ast_json)


def enhance_existing_ir_program(base_ir: IRProgram, ast_json: Dict[str, Any]) -> EnhancedIRProgram:
    """
    Convenience function to enhance existing IR program.
    
    Args:
        base_ir: Existing IR program
        ast_json: Original AST for feature extraction
        
    Returns:
        Enhanced IR program
    """
    integrator = AdvancedFeatureIntegrator()
    return integrator.enhance_existing_ir(base_ir, ast_json)


def validate_enhanced_ir_program(enhanced_ir: EnhancedIRProgram) -> Dict[str, Any]:
    """
    Convenience function to validate enhanced IR program.
    
    Args:
        enhanced_ir: Enhanced IR program to validate
        
    Returns:
        Validation report dictionary
    """
    validator = AdvancedFeatureValidator()
    validator.validate_enhanced_ir(enhanced_ir)
    return validator.get_validation_report()


# =============================================================================
# INTEGRATION WITH EXISTING PIPELINE
# =============================================================================

def integrate_with_existing_pipeline():
    """
    Integration point for existing conversion pipeline.
    
    This function can be called from existing code to enable
    advanced features without breaking existing functionality.
    """
    logger.info("Advanced COBOL features integration enabled")
    
    # Register enhanced builder as default
    # This would be done in the main conversion service
    pass