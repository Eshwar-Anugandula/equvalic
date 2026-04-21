"""
Enhanced IR to Text Summary Service V2 - With Intelligent Truncation
Handles very large IRs by intelligently truncating while preserving critical information
"""
import json
from typing import Dict, Any, List, Optional
from pathlib import Path


class EnhancedIRSummaryServiceV2:
    """Service for converting IR to detailed text descriptions with intelligent truncation"""
    
    def __init__(self, max_output_chars: int = 15000):
        """
        Initialize the service
        
        Args:
            max_output_chars: Maximum output size in characters (default: 15000)
                              GPT-4 has ~128K tokens (~512K chars), but we keep it reasonable
                              15K chars ≈ 3750 tokens, leaving plenty of room for response
        """
        self.max_output_chars = max_output_chars
    
    def ir_to_text(self, ir_data: Dict[str, Any], max_chars: Optional[int] = None) -> str:
        """
        Convert IR to comprehensive text description with intelligent truncation.
        
        Strategy:
        1. Always include program overview (small, critical)
        2. Prioritize data structures (most important for conversion)
        3. Include banking features if space allows
        4. Include control flow summary
        5. Include I/O if space allows
        6. Include business logic patterns if space allows
        
        Args:
            ir_data: IR.json content with enhanced features
            max_chars: Maximum output size (overrides default)
            
        Returns:
            Detailed text description of the program (intelligently truncated if needed)
        """
        max_size = max_chars or self.max_output_chars
        
        sections = []
        
        # 1. Program Overview (always include - small, ~200 chars)
        overview = self._generate_program_overview(ir_data)
        sections.append(overview)
        
        # Calculate remaining budget
        current_size = len(overview)
        remaining_budget = max_size - current_size - 500  # Reserve 500 for truncation messages
        
        # 2. Data Structures (prioritize - most important, allocate 40% of remaining)
        data_budget = int(remaining_budget * 0.4)
        data_section = self._generate_data_structures_section_truncated(ir_data, max_chars=data_budget)
        sections.append(data_section)
        current_size += len(data_section)
        remaining_budget = max_size - current_size - 500
        
        # 3. Banking Features (high priority for banking apps, allocate 15% of remaining)
        if remaining_budget > 1000:
            banking_budget = int(remaining_budget * 0.15)
            banking_section = self._generate_banking_features_section_truncated(ir_data, max_chars=banking_budget)
            if banking_section:
                sections.append(banking_section)
                current_size += len(banking_section)
                remaining_budget = max_size - current_size - 500
        
        # 4. Control Flow (medium priority, allocate 25% of remaining)
        if remaining_budget > 1000:
            control_budget = int(remaining_budget * 0.25)
            control_section = self._generate_control_flow_section_truncated(ir_data, max_chars=control_budget)
            sections.append(control_section)
            current_size += len(control_section)
            remaining_budget = max_size - current_size - 500
        
        # 5. I/O Operations (medium priority, allocate 15% of remaining)
        if remaining_budget > 500:
            io_budget = int(remaining_budget * 0.15)
            io_section = self._generate_io_section_truncated(ir_data, max_chars=io_budget)
            if io_section:
                sections.append(io_section)
                current_size += len(io_section)
                remaining_budget = max_size - current_size - 500
        
        # 6. Business Logic Patterns (low priority - can be inferred, use remaining)
        if remaining_budget > 500:
            business_section = self._generate_business_logic_section_truncated(ir_data, max_chars=remaining_budget)
            if business_section:
                sections.append(business_section)
        
        result = "\n\n".join(filter(None, sections))
        
        # Final safety check - if still too large, hard truncate with message
        if len(result) > max_size:
            result = result[:max_size - 200] + "\n\n... [TRUNCATED: IR exceeds context limit. Showing most critical information.]"
        
        return result
    
    def _generate_program_overview(self, ir_data: Dict[str, Any]) -> str:
        """Generate program overview section (always small)"""
        program_name = ir_data.get("program_name", "UNKNOWN")
        
        # Count key elements
        records = ir_data.get("data_model", {}).get("records", [])
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        files = ir_data.get("io", {}).get("files", [])
        
        # Count total fields
        total_fields = sum(len(r.get("fields", [])) for r in records)
        
        overview = f"=== PROGRAM OVERVIEW ===\n"
        overview += f"Program: {program_name}\n"
        overview += f"Statistics: {len(records)} records, {total_fields} fields, {len(paragraphs)} paragraphs, {len(files)} files\n"
        
        return overview
    
    def _generate_data_structures_section_truncated(self, ir_data: Dict[str, Any], max_chars: int) -> str:
        """Generate data structures section with intelligent truncation"""
        records = ir_data.get("data_model", {}).get("records", [])
        
        if not records:
            return ""
        
        section = "=== DATA STRUCTURES ===\n"
        section += f"Total Records: {len(records)}\n"
        
        # Calculate how many records we can show
        current_size = len(section)
        records_shown = 0
        
        for record in records:
            record_text = self._format_record_truncated(record, max_chars=(max_chars - current_size) // max(1, len(records) - records_shown))
            
            if current_size + len(record_text) > max_chars - 100:
                # Not enough space, add truncation message
                remaining = len(records) - records_shown
                section += f"\n... and {remaining} more records (truncated to fit context limit)\n"
                break
            
            section += "\n" + record_text
            current_size += len(record_text)
            records_shown += 1
        
        return section
    
    def _format_record_truncated(self, record: Dict[str, Any], max_chars: int) -> str:
        """Format a single record with truncation"""
        record_name = record.get("name", "UNNAMED")
        result = f"Record: {record_name} (Level {record.get('level', 1)})\n"
        
        # Fields
        fields = record.get("fields", [])
        if fields:
            fields_text = self._format_fields_truncated(fields, max_chars=max_chars - len(result) - 200)
            result += fields_text
        
        # Level 88 Conditions (prioritize - important for business logic)
        conditions = record.get("conditions", [])
        if conditions and len(result) < max_chars - 200:
            result += f"\n  Condition Names (Level 88): {len(conditions)} conditions\n"
            for cond in conditions[:5]:  # Show first 5
                cond_name = cond.get("name", "UNNAMED")
                parent = cond.get("parent_field", "UNKNOWN")
                values = cond.get("condition_values", [])
                result += f"    - {cond_name} (when {parent} = {', '.join(values[:3])})\n"
            if len(conditions) > 5:
                result += f"    ... and {len(conditions) - 5} more conditions\n"
        
        # Level 66 RENAMES (show count if present)
        renames = record.get("renames", [])
        if renames and len(result) < max_chars - 100:
            result += f"\n  Field Aliases (Level 66): {len(renames)} aliases\n"
            for rename in renames[:3]:  # Show first 3
                rename_name = rename.get("name", "UNNAMED")
                start = rename.get("start_field", "")
                end = rename.get("end_field", "")
                if end:
                    result += f"    - {rename_name} RENAMES {start} THRU {end}\n"
                else:
                    result += f"    - {rename_name} RENAMES {start}\n"
            if len(renames) > 3:
                result += f"    ... and {len(renames) - 3} more aliases\n"
        
        return result
    
    def _format_fields_truncated(self, fields: List[Dict[str, Any]], max_chars: int, indent: int = 2) -> str:
        """Format fields with truncation"""
        result = ""
        indent_str = " " * indent
        fields_shown = 0
        
        for field in fields:
            if len(result) > max_chars - 100:
                remaining = len(fields) - fields_shown
                result += f"{indent_str}... and {remaining} more fields (truncated)\n"
                break
            
            name = field.get("name", "UNNAMED")
            level = field.get("level", 1)
            field_type = field.get("type", "UNKNOWN")
            pic = field.get("pic", "")
            
            # Basic field info (compact format)
            field_line = f"{indent_str}L{level:02d} {name}"
            
            if pic:
                field_line += f" PIC {pic}"
            
            # Add critical metadata (compact)
            metadata = field.get("metadata", {})
            flags = []
            if metadata.get("redefines"):
                flags.append(f"REDEFINES {metadata['redefines']}")
            if field.get("occurs_min"):
                if field.get("occurs_depending_on"):
                    flags.append(f"OCCURS {field.get('occurs_min')}-{field.get('occurs_max')} DEPENDING ON {field.get('occurs_depending_on')}")
                else:
                    flags.append(f"OCCURS {field.get('occurs_max')}")
            if metadata.get("is_comp3"):
                flags.append("COMP-3")
            if metadata.get("is_signed"):
                flags.append("SIGNED")
            
            if flags:
                field_line += f" [{', '.join(flags)}]"
            
            result += field_line + "\n"
            fields_shown += 1
        
        return result
    
    def _generate_banking_features_section_truncated(self, ir_data: Dict[str, Any], max_chars: int) -> str:
        """Generate banking features section with truncation"""
        records = ir_data.get("data_model", {}).get("records", [])
        
        # Collect banking fields
        comp3_fields = []
        signed_fields = []
        
        for record in records:
            for field in record.get("fields", []):
                metadata = field.get("metadata", {})
                name = field.get("name", "UNNAMED")
                record_name = record.get("name", "UNKNOWN")
                
                if metadata.get("is_comp3"):
                    comp3_fields.append(f"{record_name}.{name}")
                
                if metadata.get("is_signed"):
                    signed_fields.append(f"{record_name}.{name}")
        
        if not (comp3_fields or signed_fields):
            return ""
        
        section = "=== BANKING FEATURES ===\n"
        
        if comp3_fields:
            section += f"\nCOMP-3 Packed Decimal Fields ({len(comp3_fields)}):\n"
            # Show first N that fit
            shown = 0
            for field in comp3_fields:
                if len(section) > max_chars - 100:
                    section += f"  ... and {len(comp3_fields) - shown} more\n"
                    break
                section += f"  - {field}\n"
                shown += 1
        
        if signed_fields and len(section) < max_chars - 200:
            section += f"\nSigned Fields ({len(signed_fields)}):\n"
            shown = 0
            for field in signed_fields[:10]:  # Limit to 10
                if len(section) > max_chars - 100:
                    section += f"  ... and {len(signed_fields) - shown} more\n"
                    break
                section += f"  - {field}\n"
                shown += 1
        
        return section
    
    def _generate_control_flow_section_truncated(self, ir_data: Dict[str, Any], max_chars: int) -> str:
        """Generate control flow section with truncation"""
        control_flow = ir_data.get("control_flow", {})
        entry_point = control_flow.get("entry_point")
        paragraphs = control_flow.get("paragraphs", [])
        
        if not paragraphs:
            return ""
        
        section = "=== CONTROL FLOW ===\n"
        if entry_point:
            section += f"Entry Point: {entry_point}\n"
        section += f"Total Paragraphs: {len(paragraphs)}\n"
        
        # Show summary of first few paragraphs
        shown = 0
        for para in paragraphs:
            if len(section) > max_chars - 100:
                section += f"\n... and {len(paragraphs) - shown} more paragraphs (truncated)\n"
                break
            
            para_name = para.get("name", "UNNAMED")
            statements = para.get("statements", [])
            
            # Count statement types
            stmt_types = {}
            for stmt in statements:
                stype = stmt.get("stype", "UNKNOWN")
                stmt_types[stype] = stmt_types.get(stype, 0) + 1
            
            section += f"\n  {para_name} ({len(statements)} stmts): "
            section += ", ".join(f"{stype}:{count}" for stype, count in sorted(stmt_types.items())[:5])
            section += "\n"
            shown += 1
            
            if shown >= 10:  # Limit to 10 paragraphs
                if len(paragraphs) > 10:
                    section += f"\n... and {len(paragraphs) - 10} more paragraphs\n"
                break
        
        return section
    
    def _generate_io_section_truncated(self, ir_data: Dict[str, Any], max_chars: int) -> str:
        """Generate I/O section with truncation"""
        files = ir_data.get("io", {}).get("files", [])
        
        if not files:
            return ""
        
        section = "=== I/O OPERATIONS ===\n"
        section += f"Total Files: {len(files)}\n"
        
        shown = 0
        for file_def in files:
            if len(section) > max_chars - 100:
                section += f"\n... and {len(files) - shown} more files (truncated)\n"
                break
            
            file_name = file_def.get("name", "UNNAMED")
            org = file_def.get("organization", "N/A")
            section += f"  - {file_name} ({org})\n"
            shown += 1
        
        return section
    
    def _generate_business_logic_section_truncated(self, ir_data: Dict[str, Any], max_chars: int) -> str:
        """Generate business logic patterns section with truncation"""
        paragraphs = ir_data.get("control_flow", {}).get("paragraphs", [])
        
        # Analyze statement patterns
        arithmetic_count = 0
        io_count = 0
        conditional_count = 0
        call_count = 0
        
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
        
        if not (arithmetic_count or io_count or conditional_count):
            return ""
        
        section = "=== BUSINESS LOGIC PATTERNS ===\n"
        
        if arithmetic_count > 0:
            section += f"Arithmetic Operations: {arithmetic_count} (calculation-heavy program)\n"
        if io_count > 0:
            section += f"I/O Operations: {io_count} (data processing program)\n"
        if conditional_count > 0:
            section += f"Conditional Logic: {conditional_count} (business rules)\n"
        if call_count > 0:
            section += f"Program Calls: {call_count} (modular architecture)\n"
        
        return section


# Convenience function
def convert_ir_to_text_v2(ir_data: Dict[str, Any], max_chars: int = 15000) -> str:
    """
    Convert IR to text description with intelligent truncation.
    
    Args:
        ir_data: IR.json content
        max_chars: Maximum output size (default: 15000 chars ≈ 3750 tokens)
        
    Returns:
        Detailed text description (intelligently truncated if needed)
    """
    service = EnhancedIRSummaryServiceV2(max_output_chars=max_chars)
    return service.ir_to_text(ir_data)
