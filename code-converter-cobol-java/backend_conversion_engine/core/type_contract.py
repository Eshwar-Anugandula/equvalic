"""
Type Contract - Immutable Type Mappings for Code Generation

This module provides a frozen type contract that is:
1. Generated once during Gate A (initialization)
2. Immutable during generation
3. Injected into every generator

The contract ensures type consistency across all generators:
- ContextGenerator (DTO fields)
- ServiceGenerator (variable mapping for LLM)
- EntityGenerator (JPA columns)

Architecture Improvement #4 from IMPROVEMENT_RECOMMENDATIONS.md
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional, Tuple, FrozenSet
from utils.type_mapper import TypeMapper
from utils.naming_utils import NamingUtils

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TypeEntry:
    """Immutable type entry for a single field"""
    cobol_name: str
    java_name: str
    java_type: str
    pic_clause: str
    source: str  # 'working_storage', 'file_section', 'sql_host', etc.
    
    def is_numeric(self) -> bool:
        """Check if this is a numeric type"""
        return self.java_type in ('Integer', 'Long', 'java.math.BigDecimal', 'BigDecimal')
    
    def is_string(self) -> bool:
        """Check if this is a string type"""
        return self.java_type == 'String'
    
    def needs_null_check(self) -> bool:
        """Check if this type requires null checks (object types)"""
        return self.java_type not in ('int', 'long', 'double', 'float', 'boolean')


class TypeContract:
    """
    Immutable Type Contract for Code Generation
    
    This contract is built once and frozen. All generators must use this
    contract to ensure consistent type handling across the codebase.
    
    Key guarantees:
    - PIC 9(10) always maps to Long (not Integer)
    - PIC 9(n)V99 always maps to BigDecimal
    - PIC X(n) always maps to String
    - Type mappings are consistent with type_mappings.json
    """
    
    def __init__(self):
        self._entries: Dict[str, TypeEntry] = {}
        self._frozen: bool = False
        self._type_mapper = TypeMapper()
        self._naming = NamingUtils()
    
    @classmethod
    def build_from_ir(cls, ir_data: Dict[str, Any], program_name: str) -> 'TypeContract':
        """
        Build a frozen type contract from IR data
        
        Args:
            ir_data: Intermediate Representation (IR.json)
            program_name: Name of the COBOL program
            
        Returns:
            Frozen TypeContract instance
        """
        contract = cls()
        
        logger.info(f"Building Type Contract for {program_name}")
        
        # Extract fields from data model
        data_model = ir_data.get('data_model', {})
        records = data_model.get('records', [])
        
        for record in records:
            record_name = record.get('name', '')
            section = record.get('metadata', {}).get('section', 'WORKING-STORAGE')
            
            # Determine source type
            if section.startswith('FD-'):
                source = 'file_section'
            elif 'SQL' in record_name.upper():
                source = 'sql_host'
            else:
                source = 'working_storage'
            
            for field_def in record.get('fields', []):
                contract._add_field(field_def, source)
        
        # Freeze the contract
        contract._frozen = True
        
        logger.info(f"Type Contract built: {len(contract._entries)} entries, FROZEN")
        
        return contract
    
    def _add_field(self, field_def: Dict[str, Any], source: str):
        """Add a field to the contract (only before freezing)"""
        if self._frozen:
            raise RuntimeError("Cannot modify frozen TypeContract")
        
        cobol_name = field_def.get('name', '')
        if not cobol_name:
            return
        
        java_name = self._naming.to_camel_case(cobol_name)
        java_type = self._type_mapper.map_field_type(field_def)
        pic_clause = field_def.get('pic', '') or ''
        
        entry = TypeEntry(
            cobol_name=cobol_name,
            java_name=java_name,
            java_type=java_type,
            pic_clause=pic_clause,
            source=source
        )
        
        # Store by both COBOL and Java names for lookup
        self._entries[cobol_name.upper()] = entry
        self._entries[java_name.lower()] = entry
    
    def is_frozen(self) -> bool:
        """Check if the contract is frozen"""
        return self._frozen
    
    def get_type(self, field_name: str) -> Optional[str]:
        """
        Get Java type for a field name
        
        Args:
            field_name: COBOL name (e.g., 'WS-ACCOUNT-NUMBER') or
                       Java name (e.g., 'wsAccountNumber')
                       
        Returns:
            Java type string or None if not found
        """
        # Try exact match first
        entry = self._entries.get(field_name.upper()) or self._entries.get(field_name.lower())
        if entry:
            return entry.java_type
        return None
    
    def get_entry(self, field_name: str) -> Optional[TypeEntry]:
        """Get full TypeEntry for a field"""
        return self._entries.get(field_name.upper()) or self._entries.get(field_name.lower())
    
    def validate_assignment(self, target_field: str, source_type: str) -> Tuple[bool, Optional[str]]:
        """
        Validate if an assignment is type-compatible
        
        Args:
            target_field: Target field name
            source_type: Source Java type
            
        Returns:
            Tuple of (is_valid, conversion_code_if_needed)
        """
        target_type = self.get_type(target_field)
        if not target_type:
            return (True, None)  # Unknown field, allow it
        
        # Same type - always valid
        if target_type == source_type:
            return (True, None)
        
        # Compatible conversions
        compatible_conversions = {
            ('Integer', 'int'): None,
            ('Long', 'long'): None,
            ('int', 'Integer'): None,
            ('long', 'Long'): None,
            ('Integer', 'Long'): 'Long.valueOf({})',
            ('Long', 'Integer'): '{}.intValue()',
            ('String', 'Integer'): 'String.valueOf({})',
            ('String', 'Long'): 'String.valueOf({})',
            ('Integer', 'String'): 'Integer.parseInt({})',
            ('Long', 'String'): 'Long.parseLong({})',
            ('BigDecimal', 'Integer'): 'BigDecimal.valueOf({})',
            ('BigDecimal', 'Long'): 'BigDecimal.valueOf({})',
            ('java.math.BigDecimal', 'Integer'): 'BigDecimal.valueOf({})',
            ('java.math.BigDecimal', 'Long'): 'BigDecimal.valueOf({})',
        }
        
        conversion = compatible_conversions.get((target_type, source_type))
        if conversion is not None:
            return (True, conversion)
        
        # Check for BigDecimal aliases
        if 'BigDecimal' in target_type and 'BigDecimal' in source_type:
            return (True, None)
        
        return (False, None)
    
    def get_substring_fix(self, field_name: str) -> Optional[str]:
        """
        Get code to convert a field for substring operations
        
        Integer fields need String.valueOf() before .substring()
        
        Args:
            field_name: Field name
            
        Returns:
            Conversion wrapper or None if already String
        """
        field_type = self.get_type(field_name)
        if not field_type:
            return None
        
        if field_type == 'String':
            return None  # No conversion needed
        
        if field_type in ('Integer', 'Long', 'int', 'long'):
            return 'String.valueOf({})'
        
        if 'BigDecimal' in field_type:
            return '{}.toPlainString()'
        
        return 'String.valueOf({})'
    
    def get_all_entries(self) -> List[TypeEntry]:
        """Get all type entries (deduplicated)"""
        seen = set()
        entries = []
        for entry in self._entries.values():
            if entry.cobol_name not in seen:
                entries.append(entry)
                seen.add(entry.cobol_name)
        return sorted(entries, key=lambda e: e.cobol_name)
    
    def generate_variable_mapping_for_llm(self) -> str:
        """
        Generate variable mapping documentation for LLM prompt
        
        Returns formatted string showing all fields with their types
        """
        lines = [
            "## Type Contract (IMMUTABLE)",
            "",
            "The following type mappings are FIXED and CANNOT be changed:",
            "",
            "| COBOL Field | Java Field | Java Type | Notes |",
            "|-------------|------------|-----------|-------|"
        ]
        
        for entry in self.get_all_entries():
            notes = []
            if entry.java_type == 'Long':
                notes.append("Use Long, NOT Integer")
            if 'BigDecimal' in entry.java_type:
                notes.append("Use BigDecimal arithmetic")
            if entry.source == 'file_section':
                notes.append("FILE SECTION field")
            
            lines.append(
                f"| {entry.cobol_name} | {entry.java_name} | "
                f"{entry.java_type} | {', '.join(notes) or '-'} |"
            )
        
        return "\n".join(lines)
    
    def __len__(self) -> int:
        """Return number of unique entries"""
        return len(set(e.cobol_name for e in self._entries.values()))
    
    def __contains__(self, field_name: str) -> bool:
        """Check if a field is in the contract"""
        return field_name.upper() in self._entries or field_name.lower() in self._entries


# Global contract cache
_contract_cache: Dict[str, TypeContract] = {}


def get_type_contract(program_name: str) -> Optional[TypeContract]:
    """Get cached type contract for a program"""
    return _contract_cache.get(program_name)


def build_type_contract(ir_data: Dict[str, Any], program_name: str) -> TypeContract:
    """Build and cache a type contract"""
    contract = TypeContract.build_from_ir(ir_data, program_name)
    _contract_cache[program_name] = contract
    return contract


def clear_contract_cache():
    """Clear the contract cache"""
    _contract_cache.clear()
