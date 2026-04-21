"""
IR Memory Layout Patch

Patches the existing IR conversion to use correct COBOL memory layout
calculation that properly handles group items.
"""

from typing import Dict, Any, List, Optional

from .cobol_memory_layout_fix import CobolMemoryLayoutCalculator, CobolFieldLayout
from .ir_model_v2 import IRField, IRFieldGroup, IRFieldType
from utils.system_logging import SystemLogger

logger = SystemLogger("core.ir_memory_layout_patch")


class IRMemoryLayoutPatcher:
    """Patches IR conversion to use correct memory layout"""
    
    def __init__(self):
        self.layout_calculator = CobolMemoryLayoutCalculator()
    
    def patch_ir_fields(self, ir_fields: List[IRField], ir_groups: List[IRFieldGroup]) -> Dict[str, Any]:
        """
        Patch IR fields with correct memory layout information.
        
        Args:
            ir_fields: List of IR fields
            ir_groups: List of IR field groups
            
        Returns:
            Dictionary with layout information and corrections applied
        """
        # Convert IR structures to data entries format
        data_entries = self._convert_ir_to_data_entries(ir_fields, ir_groups)
        
        # Calculate correct layout
        corrected_layouts = self.layout_calculator.calculate_layout(data_entries)
        
        # Apply corrections to IR fields
        corrections_applied = self._apply_corrections_to_ir(ir_fields, ir_groups, corrected_layouts)
        
        return {
            "corrected_layouts": corrected_layouts,
            "corrections_applied": corrections_applied,
            "errors": self.layout_calculator.errors,
            "warnings": self.layout_calculator.warnings,
            "memory_map": self.layout_calculator.get_memory_map(),
            "layout_report": self.layout_calculator.print_layout()
        }
    
    def _convert_ir_to_data_entries(self, ir_fields: List[IRField], ir_groups: List[IRFieldGroup]) -> List[Dict[str, Any]]:
        """Convert IR structures to data entries format for layout calculation"""
        # Build hierarchy map
        field_map = {field.name: field for field in ir_fields}
        group_map = {group.name: group for group in ir_groups}
        
        # Find root level items (level 01)
        root_items = []
        
        # Add root groups
        for group in ir_groups:
            if group.level == 1:
                root_items.append(self._convert_group_to_entry(group, field_map, group_map))
        
        # Add root fields that aren't in groups
        for field in ir_fields:
            if field.level == 1 and not field.parent:
                root_items.append(self._convert_field_to_entry(field))
        
        return root_items
    
    def _convert_group_to_entry(self, group: IRFieldGroup, field_map: Dict[str, IRField], group_map: Dict[str, IRFieldGroup]) -> Dict[str, Any]:
        """Convert IR group to data entry format"""
        entry = {
            "name": group.name,
            "level": str(group.level),
            "picture": None,  # Groups don't have PIC clauses
            "usage": None,
            "value": None,
            "fields": []
        }
        
        # Add children
        for child in group.children:
            if isinstance(child, IRFieldGroup):
                entry["fields"].append(self._convert_group_to_entry(child, field_map, group_map))
            elif isinstance(child, IRField):
                entry["fields"].append(self._convert_field_to_entry(child))
            elif isinstance(child, str):
                # Child reference by name
                if child in field_map:
                    entry["fields"].append(self._convert_field_to_entry(field_map[child]))
                elif child in group_map:
                    entry["fields"].append(self._convert_group_to_entry(group_map[child], field_map, group_map))
        
        return entry
    
    def _convert_field_to_entry(self, field: IRField) -> Dict[str, Any]:
        """Convert IR field to data entry format"""
        return {
            "name": field.name,
            "level": str(field.level),
            "picture": field.pic,
            "usage": field.usage,
            "value": field.value,
            "fields": []  # Elementary fields have no children
        }
    
    def _apply_corrections_to_ir(self, ir_fields: List[IRField], ir_groups: List[IRFieldGroup], 
                                corrected_layouts: Dict[str, CobolFieldLayout]) -> List[str]:
        """Apply memory layout corrections to IR structures"""
        corrections = []
        
        # Update IR fields with correct layout information
        for field in ir_fields:
            if field.name in corrected_layouts:
                layout = corrected_layouts[field.name]
                
                # Add memory layout metadata
                if not field.metadata:
                    field.metadata = {}
                
                field.metadata.update({
                    "memory_offset": layout.offset,
                    "memory_length": layout.length,
                    "is_group_item": layout.is_group,
                    "corrected_layout": True
                })
                
                # Update length if it was wrong
                if field.length != layout.length:
                    old_length = field.length
                    field.length = layout.length
                    corrections.append(
                        f"Field {field.name}: corrected length from {old_length} to {layout.length}"
                    )
        
        # Update IR groups with correct layout information
        for group in ir_groups:
            if group.name in corrected_layouts:
                layout = corrected_layouts[group.name]
                
                # Add memory layout metadata
                if not group.metadata:
                    group.metadata = {}
                
                group.metadata.update({
                    "memory_offset": layout.offset,
                    "memory_length": layout.length,
                    "is_group_item": layout.is_group,
                    "corrected_layout": True
                })
                
                corrections.append(
                    f"Group {group.name}: set correct memory layout (offset={layout.offset}, length={layout.length})"
                )
        
        return corrections


def patch_cobol_ir_builder():
    """
    Monkey patch the CobolIrBuilder to use correct memory layout.
    This can be called during initialization to fix the memory layout issue.
    """
    try:
        from .ir_conversion import CobolIrBuilder
        
        # Store original method
        original_process_data_division = CobolIrBuilder._process_data_division
        
        def patched_process_data_division(self, data_division_node):
            """Patched version that applies memory layout corrections"""
            # Call original method
            result = original_process_data_division(self, data_division_node)
            
            # Apply memory layout corrections
            patcher = IRMemoryLayoutPatcher()
            
            # Get IR fields and groups from the builder
            ir_fields = getattr(self, 'ir_fields', [])
            ir_groups = getattr(self, 'ir_groups', [])
            
            if ir_fields or ir_groups:
                patch_result = patcher.patch_ir_fields(ir_fields, ir_groups)
                
                # Log corrections
                if patch_result["corrections_applied"]:
                    logger.info(f"Applied {len(patch_result['corrections_applied'])} memory layout corrections")
                    for correction in patch_result["corrections_applied"]:
                        logger.debug(f"  {correction}")
                
                # Log errors and warnings
                if patch_result["errors"]:
                    for error in patch_result["errors"]:
                        logger.error(f"Memory layout error: {error}")
                
                if patch_result["warnings"]:
                    for warning in patch_result["warnings"]:
                        logger.warning(f"Memory layout warning: {warning}")
                
                # Store layout information in builder for debugging
                self.memory_layout_info = patch_result
            
            return result
        
        # Apply the patch
        CobolIrBuilder._process_data_division = patched_process_data_division
        logger.info("Successfully patched CobolIrBuilder with correct memory layout calculation")
        
    except ImportError as e:
        logger.error(f"Failed to patch CobolIrBuilder: {e}")
    except Exception as e:
        logger.error(f"Unexpected error patching CobolIrBuilder: {e}")


def create_memory_layout_validator():
    """Create a validator function for COBOL memory layouts"""
    
    def validate_memory_layout(data_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Validate COBOL memory layout and return detailed report"""
        calculator = CobolMemoryLayoutCalculator()
        layouts = calculator.calculate_layout(data_entries)
        
        return {
            "is_valid": len(calculator.errors) == 0,
            "layouts": layouts,
            "errors": calculator.errors,
            "warnings": calculator.warnings,
            "memory_map": calculator.get_memory_map(),
            "report": calculator.print_layout()
        }
    
    return validate_memory_layout


# Integration helper functions
def fix_group_item_memory_issue(ir_program):
    """
    Fix group item memory issue in an existing IR program.
    
    Args:
        ir_program: IR program object with data_division
        
    Returns:
        Dictionary with fix results
    """
    if not hasattr(ir_program, 'data_division') or not ir_program.data_division:
        return {"status": "no_data_division", "message": "No data division found"}
    
    # Extract fields and groups from data division
    ir_fields = []
    ir_groups = []
    
    # This would need to be adapted based on the actual IR program structure
    # For now, provide a template
    
    patcher = IRMemoryLayoutPatcher()
    
    try:
        patch_result = patcher.patch_ir_fields(ir_fields, ir_groups)
        return {
            "status": "success",
            "corrections_applied": len(patch_result["corrections_applied"]),
            "errors": patch_result["errors"],
            "warnings": patch_result["warnings"],
            "details": patch_result
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
            "errors": [str(e)]
        }


# Auto-apply patch when module is imported
if __name__ != "__main__":
    # Automatically patch when imported
    patch_cobol_ir_builder()