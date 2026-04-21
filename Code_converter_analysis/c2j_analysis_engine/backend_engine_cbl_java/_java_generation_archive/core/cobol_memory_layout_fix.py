"""
COBOL Memory Layout Fix

Fixes the issue where COBOL group items are incorrectly treated as occupying
physical memory. Group items should have zero length and their children
should start at the same memory offset.

This module provides corrected memory layout calculation for COBOL data structures.
"""

from __future__ import annotations
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
import re
from utils.system_logging import SystemLogger

logger = SystemLogger("core.cobol_memory_layout_fix")


@dataclass
class CobolFieldLayout:
    """Represents the memory layout of a COBOL field"""
    name: str
    level: int
    offset: int
    length: int
    is_group: bool
    pic_clause: Optional[str] = None
    usage: Optional[str] = None
    parent: Optional[str] = None
    children: List[str] = None
    
    def __post_init__(self):
        if self.children is None:
            self.children = []


class CobolMemoryLayoutCalculator:
    """Calculates correct COBOL memory layouts handling group items properly"""
    
    def __init__(self):
        self.field_layouts: Dict[str, CobolFieldLayout] = {}
        self.errors: List[str] = []
        self.warnings: List[str] = []
    
    def calculate_layout(self, data_entries: List[Dict[str, Any]]) -> Dict[str, CobolFieldLayout]:
        """
        Calculate memory layout for COBOL data entries.
        
        Args:
            data_entries: List of data entry dictionaries from AST processing
            
        Returns:
            Dictionary mapping field names to their memory layouts
        """
        self.field_layouts.clear()
        self.errors.clear()
        self.warnings.clear()
        
        # First pass: Create all field entries
        for entry in data_entries:
            self._create_field_entries(entry, parent_name=None)
        
        # Second pass: Calculate offsets correctly
        self._calculate_offsets()
        
        # Third pass: Validate layout
        self._validate_layout()
        
        return self.field_layouts.copy()
    
    def _create_field_entries(self, entry: Dict[str, Any], parent_name: Optional[str] = None):
        """Create field entries from data entry dictionary"""
        name = entry.get("name", "UNKNOWN")
        level = self._parse_level(entry.get("level", "01"))
        pic_clause = entry.get("picture")
        usage = entry.get("usage")
        
        # Determine if this is a group item
        is_group = pic_clause is None
        
        # Calculate length
        if is_group:
            # Group items have zero length - they're logical containers
            length = 0
        else:
            # Elementary items have actual length based on PIC clause
            length = self._calculate_pic_length(pic_clause, usage)
        
        # Create field layout
        layout = CobolFieldLayout(
            name=name,
            level=level,
            offset=0,  # Will be calculated in second pass
            length=length,
            is_group=is_group,
            pic_clause=pic_clause,
            usage=usage,
            parent=parent_name
        )
        
        self.field_layouts[name] = layout
        
        # Add this field as child of parent
        if parent_name and parent_name in self.field_layouts:
            self.field_layouts[parent_name].children.append(name)
        
        # Process nested fields
        for nested_entry in entry.get("fields", []):
            self._create_field_entries(nested_entry, parent_name=name)
    
    def _parse_level(self, level_str: str) -> int:
        """Parse level number from string"""
        try:
            return int(level_str)
        except (ValueError, TypeError):
            return 1
    
    def _calculate_pic_length(self, pic_clause: Optional[str], usage: Optional[str] = None) -> int:
        """Calculate length of elementary field from PIC clause"""
        if not pic_clause:
            return 0
        
        # Clean up PIC clause
        pic = pic_clause.upper().strip()
        if pic.startswith("PIC ") or pic.startswith("PICTURE "):
            pic = pic.split(None, 1)[1] if len(pic.split(None, 1)) > 1 else ""
        
        length = 0
        
        # Handle different PIC patterns
        # X(n) or A(n) - character fields
        char_matches = re.finditer(r'[XA]\((\d+)\)', pic)
        for match in char_matches:
            length += int(match.group(1))
        
        # Count individual X's and A's not in parentheses
        # Remove the (n) parts first to avoid double counting
        pic_without_parens = re.sub(r'[XA9]\(\d+\)', '', pic)
        length += pic_without_parens.count('X') + pic_without_parens.count('A')
        
        # 9(n) - numeric fields
        num_matches = re.finditer(r'9\((\d+)\)', pic)
        for match in num_matches:
            length += int(match.group(1))
        
        # Count individual 9's not in parentheses
        length += pic_without_parens.count('9')
        
        # Handle decimal point (V doesn't take space, but . might)
        if '.' in pic:
            # Actual decimal point takes no extra space in most COBOL implementations
            pass
        
        # Handle sign (S doesn't take extra space in most cases)
        if 'S' in pic:
            # Sign is usually embedded, no extra space
            pass
        
        # Adjust for USAGE clause
        if usage:
            usage_upper = usage.upper()
            if 'COMP' in usage_upper or 'BINARY' in usage_upper:
                # Binary fields - calculate based on number of digits
                if length <= 4:
                    length = 2  # COMP PIC 9(1-4) = 2 bytes
                elif length <= 9:
                    length = 4  # COMP PIC 9(5-9) = 4 bytes
                elif length <= 18:
                    length = 8  # COMP PIC 9(10-18) = 8 bytes
                else:
                    length = 16  # COMP PIC 9(19+) = 16 bytes
            elif 'COMP-3' in usage_upper or 'PACKED' in usage_upper:
                # Packed decimal - (digits + 1) / 2
                length = (length + 1) // 2
        
        return max(length, 0)
    
    def _calculate_offsets(self):
        """Calculate memory offsets for all fields"""
        # Find root level fields (level 01)
        root_fields = [
            name for name, layout in self.field_layouts.items()
            if layout.level == 1
        ]
        
        current_offset = 0
        for root_field in sorted(root_fields):
            current_offset = self._calculate_field_offset(root_field, current_offset)
    
    def _calculate_field_offset(self, field_name: str, start_offset: int) -> int:
        """
        Calculate offset for a field and its children.
        Returns the next available offset after this field.
        """
        if field_name not in self.field_layouts:
            return start_offset
        
        layout = self.field_layouts[field_name]
        layout.offset = start_offset
        
        if layout.is_group:
            # Group items have zero length - children start at same offset
            child_offset = start_offset
            max_child_end = start_offset
            
            # Process children in order
            for child_name in sorted(layout.children):
                child_end = self._calculate_field_offset(child_name, child_offset)
                max_child_end = max(max_child_end, child_end)
                child_offset = child_end
            
            # Group's effective length is determined by its children
            layout.length = max_child_end - start_offset
            return max_child_end
        else:
            # Elementary item - takes up its actual length
            return start_offset + layout.length
    
    def _validate_layout(self):
        """Validate the calculated memory layout"""
        for name, layout in self.field_layouts.items():
            # Check for negative offsets
            if layout.offset < 0:
                self.errors.append(f"Field {name} has negative offset: {layout.offset}")
            
            # Check for group items with PIC clauses
            if layout.is_group and layout.pic_clause:
                self.warnings.append(f"Group item {name} has PIC clause - this is unusual")
            
            # Check for elementary items without PIC clauses
            if not layout.is_group and not layout.pic_clause:
                self.warnings.append(f"Elementary item {name} missing PIC clause")
    
    def get_memory_map(self) -> List[Tuple[int, int, str, bool]]:
        """
        Get memory map as list of (offset, length, name, is_group) tuples.
        Sorted by offset.
        """
        memory_map = []
        for name, layout in self.field_layouts.items():
            if not layout.is_group:  # Only include elementary items in memory map
                memory_map.append((layout.offset, layout.length, name, layout.is_group))
        
        return sorted(memory_map, key=lambda x: x[0])
    
    def print_layout(self) -> str:
        """Generate a human-readable layout report"""
        lines = ["COBOL Memory Layout Report", "=" * 50]
        
        # Sort by offset for display
        sorted_fields = sorted(
            self.field_layouts.items(),
            key=lambda x: (x[1].offset, x[1].level, x[0])
        )
        
        lines.append(f"{'Field Name':<20} {'Level':<5} {'Offset':<6} {'Length':<6} {'Type':<10} {'PIC':<15}")
        lines.append("-" * 80)
        
        for name, layout in sorted_fields:
            field_type = "GROUP" if layout.is_group else "ELEM"
            pic_display = layout.pic_clause or ""
            lines.append(
                f"{name:<20} {layout.level:<5} {layout.offset:<6} {layout.length:<6} "
                f"{field_type:<10} {pic_display:<15}"
            )
        
        if self.errors:
            lines.extend(["", "ERRORS:", "-------"])
            lines.extend(self.errors)
        
        if self.warnings:
            lines.extend(["", "WARNINGS:", "---------"])
            lines.extend(self.warnings)
        
        return "\n".join(lines)


def fix_ir_field_layouts(ir_fields: List[Dict[str, Any]]) -> Dict[str, CobolFieldLayout]:
    """
    Convenience function to fix IR field layouts.
    
    Args:
        ir_fields: List of IR field dictionaries
        
    Returns:
        Dictionary of corrected field layouts
    """
    calculator = CobolMemoryLayoutCalculator()
    return calculator.calculate_layout(ir_fields)


def validate_cobol_memory_layout(data_entries: List[Dict[str, Any]]) -> Tuple[bool, List[str], List[str]]:
    """
    Validate COBOL memory layout and return validation results.
    
    Args:
        data_entries: List of data entry dictionaries
        
    Returns:
        Tuple of (is_valid, errors, warnings)
    """
    calculator = CobolMemoryLayoutCalculator()
    calculator.calculate_layout(data_entries)
    
    is_valid = len(calculator.errors) == 0
    return is_valid, calculator.errors, calculator.warnings


# Example usage and test
if __name__ == "__main__":
    # Example COBOL data structure with group items
    test_data = [
        {
            "name": "WS-TEMPS-VARS",
            "level": "01",
            "picture": None,  # Group item - no PIC
            "fields": [
                {
                    "name": "WS-TEMP-F",
                    "level": "05",
                    "picture": "PIC 9(3)V9(2)",
                    "fields": []
                },
                {
                    "name": "WS-TEMP-C", 
                    "level": "05",
                    "picture": "PIC 9(3)V9(2)",
                    "fields": []
                },
                {
                    "name": "WS-CONVERT-FLAG",
                    "level": "05", 
                    "picture": "PIC X(1)",
                    "fields": []
                }
            ]
        }
    ]
    
    calculator = CobolMemoryLayoutCalculator()
    layouts = calculator.calculate_layout(test_data)
    
    print(calculator.print_layout())
    print("\nMemory Map:")
    for offset, length, name, is_group in calculator.get_memory_map():
        print(f"  {offset:3d}-{offset+length-1:3d}: {name} ({length} bytes)")