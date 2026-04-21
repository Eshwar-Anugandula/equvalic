"""
Enhanced IR to Text Summary Service
Converts improved IR (with REDEFINES, OCCURS, Level 88, banking metadata) to rich text description for LLM
"""
import json
from typing import Dict, Any, List, Optional
from pathlib import Path


class EnhancedIRSummaryService:
    """Service for converting IR to detailed text descriptions"""
    
    def __init__(self, max_output_chars: int = 15000):
        """
        Initialize the service
        
        Args:
            max_output_chars: Maximum output size in characters (default: 15000)
                              Helps stay within LLM context limits
        """
        self.max_output_chars = max_output_chars
    
    def ir_to_text(self, ir_data: Dict[str, Any], max_chars: Optional[int] = None) -> str:
        """
        Convert IR to comprehensive text description.
        
        Args:
            ir_data: IR.json content with enhanced features
            
        Returns:
            Detailed text description of the program
        """
        sections = []
        
        # 1. Program Overview
        sections.append(self._generate_program_overview(ir_data))
        
        # 2. Data Structures (with REDEFINES, OCCURS, Level 88)
        sections.append(self._generate_data_structures_section(ir_data))
        
        # 3. Banking Features (COMP-3, PICTURE, precision)
        sections.append(self._generate_banking_features_section(ir_data))
        
        # 4. Control Flow
        sections.append(self._generate_control_flow_section(ir_data))
        
        # 5. I/O Operations
        sections.append(self._generate_io_section(ir_data))
        
        # 6. Business Logic Patterns
        sections.append(self._generate_business_logic_section(ir_data))
        
        return "\n\n".join(filter(None, sections))
    
    def _generate_program_overview(self, ir_data: Dict[str, Any]) -> str:
        """Generate program overview section"""
        program_name = ir_data.get("program_name", "UNKNOWN")
        metadata = ir_data.get("metadata", {})
        
        overview = f"=== PROGRAM OVERVIEW ===\n"
        overview += f"Program Name: {program_name}\n"
        
        if metadata:
            if "conversion_id" in metadata:
                overview += f"Conversion ID: {metadata['conversion_id']}\n"
            if "parser_type" in metadata:
                overview += f"Parser: {metadata['parser_type']}\n"
        
        # Count key elements
        records = ir_data.get("data_model", {}).get("records", [])
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        files = ir_data.get("io", {}).get("files", [])
        
        overview += f"\nProgram Statistics:\n"
        overview += f"  - Data Records: {len(records)}\n"
        overview += f"  - Paragraphs: {len(paragraphs)}\n"
        overview += f"  - Files: {len(files)}\n"
        
        return overview
    
    def _generate_data_structures_section(self, ir_data: Dict[str, Any]) -> str:
        """Generate detailed data structures section with REDEFINES, OCCURS, Level 88"""
        records = ir_data.get("data_model", {}).get("records", [])
        
        if not records:
            return ""
        
        section = "=== DATA STRUCTURES ===\n"
        
        for record in records:
            record_name = record.get("name", "UNNAMED")
            section += f"\nRecord: {record_name} (Level {record.get('level', 1)})\n"
            
            # Fields
            fields = record.get("fields", [])
            if fields:
                section += self._format_fields(fields, indent=2)
            
            # Level 88 Conditions
            conditions = record.get("conditions", [])
            if conditions:
                section += f"\n  Condition Names (Level 88):\n"
                for cond in conditions:
                    cond_name = cond.get("name", "UNNAMED")
                    parent = cond.get("parent_field", "UNKNOWN")
                    values = cond.get("condition_values", [])
                    section += f"    - {cond_name} (when {parent} = {', '.join(values)})\n"
            
            # Level 66 RENAMES
            renames = record.get("renames", [])
            if renames:
                section += f"\n  Field Aliases (Level 66 RENAMES):\n"
                for rename in renames:
                    rename_name = rename.get("name", "UNNAMED")
                    start = rename.get("start_field", "")
                    end = rename.get("end_field", "")
                    if end:
                        section += f"    - {rename_name} RENAMES {start} THRU {end}\n"
                    else:
                        section += f"    - {rename_name} RENAMES {start}\n"
        
        return section
    
    def _format_fields(self, fields: List[Dict[str, Any]], indent: int = 2) -> str:
        """Format fields with proper indentation and details"""
        result = ""
        indent_str = " " * indent
        
        for field in fields:
            name = field.get("name", "UNNAMED")
            level = field.get("level", 1)
            field_type = field.get("type", "UNKNOWN")
            pic = field.get("pic", "")
            
            # Basic field info
            field_line = f"{indent_str}Level {level:02d} {name}"
            
            # Add PICTURE clause
            if pic:
                field_line += f" PIC {pic}"
            
            # Add type
            field_line += f" ({field_type})"
            
            # Add REDEFINES
            metadata = field.get("metadata", {})
            if metadata.get("redefines"):
                field_line += f" REDEFINES {metadata['redefines']}"
            
            # Add OCCURS
            occurs_min = field.get("occurs_min")
            occurs_max = field.get("occurs_max")
            occurs_depending = field.get("occurs_depending_on")
            
            if occurs_min is not None:
                if occurs_min == occurs_max:
                    field_line += f" OCCURS {occurs_max} TIMES"
                else:
                    field_line += f" OCCURS {occurs_min} TO {occurs_max} TIMES"
                
                if occurs_depending:
                    field_line += f" DEPENDING ON {occurs_depending}"
            
            # Add USAGE
            usage = field.get("usage")
            if usage:
                field_line += f" USAGE {usage}"
            
            # Add banking metadata
            if metadata.get("is_comp3"):
                field_line += " [COMP-3 Packed Decimal]"
            if metadata.get("is_signed"):
                field_line += " [Signed]"
            if metadata.get("integer_digits") is not None:
                field_line += f" [Int:{metadata['integer_digits']}, Dec:{metadata.get('decimal_digits', 0)}]"
            
            # Add precision/scale
            precision = field.get("precision")
            scale = field.get("scale")
            if precision is not None:
                field_line += f" [Precision:{precision}"
                if scale is not None:
                    field_line += f", Scale:{scale}"
                field_line += "]"
            
            # Add initial value
            initial_value = field.get("initial_value")
            if initial_value:
                field_line += f" VALUE {initial_value}"
            
            result += field_line + "\n"
        
        return result
    
    def _generate_banking_features_section(self, ir_data: Dict[str, Any]) -> str:
        """Generate banking-specific features section"""
        records = ir_data.get("data_model", {}).get("records", [])
        
        # Collect banking fields
        comp3_fields = []
        signed_fields = []
        decimal_fields = []
        
        for record in records:
            for field in record.get("fields", []):
                metadata = field.get("metadata", {})
                name = field.get("name", "UNNAMED")
                record_name = record.get("name", "UNKNOWN")
                
                if metadata.get("is_comp3"):
                    comp3_fields.append(f"{record_name}.{name}")
                
                if metadata.get("is_signed"):
                    signed_fields.append(f"{record_name}.{name}")
                
                scale = field.get("scale")
                if scale is not None and scale > 0:
                    precision = field.get("precision", 0)
                    decimal_fields.append(f"{record_name}.{name} ({precision},{scale})")
        
        if not (comp3_fields or signed_fields or decimal_fields):
            return ""
        
        section = "=== BANKING FEATURES ===\n"
        
        if comp3_fields:
            section += f"\nCOMP-3 Packed Decimal Fields ({len(comp3_fields)}):\n"
            for field in comp3_fields[:10]:  # Limit to first 10
                section += f"  - {field}\n"
            if len(comp3_fields) > 10:
                section += f"  ... and {len(comp3_fields) - 10} more\n"
        
        if signed_fields:
            section += f"\nSigned Fields ({len(signed_fields)}):\n"
            for field in signed_fields[:10]:
                section += f"  - {field}\n"
            if len(signed_fields) > 10:
                section += f"  ... and {len(signed_fields) - 10} more\n"
        
        if decimal_fields:
            section += f"\nDecimal Fields with Precision ({len(decimal_fields)}):\n"
            for field in decimal_fields[:10]:
                section += f"  - {field}\n"
            if len(decimal_fields) > 10:
                section += f"  ... and {len(decimal_fields) - 10} more\n"
        
        return section
    
    def _generate_control_flow_section(self, ir_data: Dict[str, Any]) -> str:
        """Generate control flow section"""
        control_flow = ir_data.get("control_flow", {})
        entry_point = control_flow.get("entry_point")
        paragraphs = control_flow.get("paragraphs", [])
        
        if not paragraphs:
            return ""
        
        section = "=== CONTROL FLOW ===\n"
        
        if entry_point:
            section += f"Entry Point: {entry_point}\n"
        
        section += f"\nParagraphs ({len(paragraphs)}):\n"
        
        for para in paragraphs[:15]:  # Limit to first 15
            para_name = para.get("name", "UNNAMED")
            statements = para.get("statements", [])
            
            section += f"\n  {para_name} ({len(statements)} statements):\n"
            
            # Summarize statement types
            stmt_types = {}
            for stmt in statements:
                stype = stmt.get("stype", "UNKNOWN")
                stmt_types[stype] = stmt_types.get(stype, 0) + 1
            
            for stype, count in sorted(stmt_types.items()):
                section += f"    - {stype}: {count}\n"
        
        if len(paragraphs) > 15:
            section += f"\n  ... and {len(paragraphs) - 15} more paragraphs\n"
        
        return section
    
    def _generate_io_section(self, ir_data: Dict[str, Any]) -> str:
        """Generate I/O operations section"""
        files = ir_data.get("io", {}).get("files", [])
        
        if not files:
            return ""
        
        section = "=== I/O OPERATIONS ===\n"
        section += f"\nFiles ({len(files)}):\n"
        
        for file_def in files:
            file_name = file_def.get("name", "UNNAMED")
            filename = file_def.get("filename", "N/A")
            org = file_def.get("organization", "N/A")
            access = file_def.get("access_mode", "N/A")
            
            section += f"  - {file_name}\n"
            section += f"      Filename: {filename}\n"
            section += f"      Organization: {org}\n"
            section += f"      Access Mode: {access}\n"
        
        return section
    
    def _generate_business_logic_section(self, ir_data: Dict[str, Any]) -> str:
        """Generate business logic patterns section"""
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        
        # Analyze statement patterns
        arithmetic_count = 0
        io_count = 0
        conditional_count = 0
        call_count = 0
        function_calls = []
        
        for para in paragraphs:
            for stmt in para.get("statements", []):
                stype = stmt.get("stype", "")
                
                if stype in ["ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "COMPUTE"]:
                    arithmetic_count += 1
                elif stype in ["READ", "WRITE", "DISPLAY", "ACCEPT"]:
                    io_count += 1
                elif stype in ["IF", "EVALUATE"]:
                    conditional_count += 1
                elif stype == "CALL":
                    call_count += 1
                
                # Collect function calls
                if stype == "COMPUTE":
                    expr = stmt.get("data", {}).get("expression", "")
                    if "FUNCTION" in str(expr).upper():
                        function_calls.append(expr)
        
        if not (arithmetic_count or io_count or conditional_count):
            return ""
        
        section = "=== BUSINESS LOGIC PATTERNS ===\n"
        
        if arithmetic_count > 0:
            section += f"\nArithmetic Operations: {arithmetic_count}\n"
            section += f"  - Indicates calculation-heavy program (banking/financial)\n"
        
        if io_count > 0:
            section += f"\nI/O Operations: {io_count}\n"
            section += f"  - Indicates data processing/batch program\n"
        
        if conditional_count > 0:
            section += f"\nConditional Logic: {conditional_count}\n"
            section += f"  - Indicates business rule processing\n"
        
        if call_count > 0:
            section += f"\nProgram Calls: {call_count}\n"
            section += f"  - Indicates modular architecture\n"
        
        if function_calls:
            section += f"\nFunction Calls ({len(function_calls)}):\n"
            unique_functions = set()
            for func in function_calls:
                # Extract function name
                import re
                match = re.search(r'FUNCTION\s+([A-Z\-]+)', str(func).upper())
                if match:
                    unique_functions.add(match.group(1))
            
            for func in sorted(unique_functions):
                section += f"  - {func}\n"
        
        return section


# Convenience function
def convert_ir_to_text(ir_data: Dict[str, Any]) -> str:
    """
    Convert IR to text description.
    
    Args:
        ir_data: IR.json content
        
    Returns:
        Detailed text description
    """
    service = EnhancedIRSummaryService()
    return service.ir_to_text(ir_data)
