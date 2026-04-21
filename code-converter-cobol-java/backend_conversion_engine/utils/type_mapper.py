"""
COBOL to Java type mapping utility
Maps COBOL PIC clauses to appropriate Java types
Uses type_mappings.json configuration for consistent type handling
"""

import re
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class TypeMapper:
    """Maps COBOL field types to Java types using configuration"""
    
    def __init__(self, config_path: Optional[Path] = None):
        """
        Initialize TypeMapper with optional configuration file
        
        Args:
            config_path: Path to type_mappings.json (default: config/type_mappings.json)
        """
        if config_path is None:
            config_path = Path(__file__).parent.parent / "config" / "type_mappings.json"
        
        self.config_path = config_path
        self.config = self._load_config()
        self.rules = self.config.get("type_mapping_rules", [])
        self.special_types = self.config.get("special_types", {})
        self.custom_rules = self.config.get("customization", {}).get("custom_rules", [])
    
    def _load_config(self) -> Dict[str, Any]:
        """Load configuration from JSON file with fallback"""
        try:
            with open(self.config_path, 'r') as f:
                logger.info(f"Loaded type mappings from {self.config_path}")
                return json.load(f)
        except FileNotFoundError:
            logger.warning(f"Type mapping configuration not found: {self.config_path}. Using fallback logic.")
            return {}
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in type mapping configuration: {e}. Using fallback.")
            return {}
    
    def map_field_type(self, field: dict) -> str:
        """
        Map COBOL field to Java type using enriched metadata and configuration
        
        Args:
            field: Field definition with 'pic', 'usage', 'name', etc.
        
        Returns:
            Java type as string (e.g., 'Long', 'String', 'BigDecimal')
        """
        pic = field.get('pic', '') or ''
        usage = field.get('usage', 'DISPLAY')
        field_name = field.get('name', '')
        
        # Check custom rules first (field name patterns)
        custom_type = self._check_custom_rules(field_name)
        if custom_type:
            return custom_type
        
        # Check special types (date, time, boolean based on naming hints)
        special_type = self._check_special_types(field_name, pic)
        if special_type:
            return special_type
        
        # Fall back to PIC-based mapping
        return self._map_from_pic(pic, usage)
    
    def _check_custom_rules(self, field_name: str) -> Optional[str]:
        """Check if field matches any custom rules"""
        for rule in self.custom_rules:
            patterns = rule.get("field_name_patterns", [])
            for pattern in patterns:
                if pattern.upper() in field_name.upper():
                    return rule.get("override_domain_type", "String")
        return None
    
    def _check_special_types(self, field_name: str, pic: str) -> Optional[str]:
        """Check if field matches special types based on naming hints"""
        for type_name, type_config in self.special_types.items():
            naming_hints = type_config.get("naming_hints", [])
            for hint in naming_hints:
                # Check if hint appears as complete segment
                field_segments = field_name.upper().replace('_', '-').split('-')
                if hint.upper() in field_segments:
                    return type_config.get("domain_type", "String")
        return None
    
    def _map_from_pic(self, pic: str, usage: str) -> str:
        """Map COBOL PIC to Java type using standard rules"""
        # Handle None or empty PIC
        if not pic:
            return 'String'
        
        # Decimal/Numeric with decimal point
        if 'V' in pic or usage == 'COMP-3':
            return 'java.math.BigDecimal'
        
        # Signed numeric with decimals
        if pic.startswith('S') and 'V' in pic:
            return 'java.math.BigDecimal'
        
        # Numeric (integer) - including signed
        if '9' in pic and 'X' not in pic and 'A' not in pic:
            size = self._extract_size(pic)
            if size > 18:
                return 'java.math.BigDecimal'
            elif size > 9:
                return 'Long'
            else:
                return 'Integer'
        
        # Alphanumeric
        if pic.startswith('X') or 'X' in pic:
            return 'String'
        
        # Alphabetic
        if pic.startswith('A'):
            return 'String'
        
        # Default
        return 'String'
    
    def _extract_size(self, pic: str) -> int:
        """Extract numeric size from PIC clause"""
        # Handle PIC 9(10) or PIC 9(10)V99
        match = re.search(r'9\((\d+)\)', pic)
        if match:
            return int(match.group(1))
        
        # Handle PIC 999 (count 9s)
        return pic.count('9')
    
    def get_column_length(self, field: dict) -> int:
        """Get column length for @Column annotation"""
        pic = field.get('pic', '')
        
        if pic.startswith('X'):
            match = re.search(r'X\((\d+)\)', pic)
            if match:
                return int(match.group(1))
            return pic.count('X')
        
        return None
