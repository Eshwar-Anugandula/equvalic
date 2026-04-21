"""
Type Mapper - Loads and applies COBOL to Java type mapping rules
"""

import json
import re
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class CobolField:
    """Represents a COBOL field"""
    name: str
    pic_clause: str
    length: int
    decimals: int = 0
    is_signed: bool = False
    usage: Optional[str] = None  # COMP, COMP-3, etc.
    level: int = 5
    
    def is_numeric(self) -> bool:
        """Check if field is numeric"""
        return '9' in self.pic_clause.upper()
    
    def is_alphanumeric(self) -> bool:
        """Check if field is alphanumeric"""
        return 'X' in self.pic_clause.upper()
    
    def is_alphabetic(self) -> bool:
        """Check if field is alphabetic"""
        return 'A' in self.pic_clause.upper() and 'X' not in self.pic_clause.upper()
    
    def has_decimals(self) -> bool:
        """Check if field has decimal places"""
        return self.decimals > 0 or 'V' in self.pic_clause.upper() or '.' in self.pic_clause


@dataclass
class TypeMapping:
    """Represents a type mapping result"""
    rule_id: str
    domain_type: str
    dao_type: str
    dao_to_domain_conversion: str
    domain_to_dao_conversion: str
    dao_to_domain_null_safe: str
    domain_to_dao_null_safe: str
    parsing_method: str
    formatting_method: str
    requires_imports: List[str]


class TypeMapper:
    """Maps COBOL types to Java types using configuration"""
    
    def __init__(self, config_path: Optional[Path] = None):
        """
        Initialize TypeMapper with configuration file
        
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
        self.null_handling = self.config.get("null_handling", {})
        self.parsing_methods = self.config.get("parsing_methods", {})
        self.formatting_methods = self.config.get("formatting_methods", {})
    
    def _load_config(self) -> Dict[str, Any]:
        """Load configuration from JSON file with fallback"""
        try:
            with open(self.config_path, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            logger.warning(f"Type mapping configuration not found: {self.config_path}. Using fallback logic.")
            # Return minimal fallback configuration
            return {
                "type_mapping_rules": [
                    {
                        "rule_id": "fallback_string",
                        "name": "fallback_string",
                        "description": "Fallback rule for any field",
                        "pattern": {"fallback": True},
                        "domain_type": "String",
                        "dao_type": "String",
                        "conversion": {"dao_to_domain": "value", "domain_to_dao": "value"}
                    }
                ],
                "special_types": {},
                "parsing_methods": {},
                "formatting_methods": {}
            }
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in type mapping configuration: {e}. Using fallback.")
            return {
                "type_mapping_rules": [
                    {
                        "rule_id": "fallback_string",
                        "name": "fallback_string",
                        "pattern": {"fallback": True},
                        "domain_type": "String",
                        "dao_type": "String"
                    }
                ],
                "special_types": {},
                "parsing_methods": {},
                "formatting_methods": {}
            }
    
    def get_type_mapping(self, field: CobolField) -> TypeMapping:
        """
        Get type mapping for a COBOL field
        
        Args:
            field: CobolField instance
            
        Returns:
            TypeMapping with domain type, DAO type, and conversion code
        """
        # Check custom rules first (highest priority)
        custom_mapping = self._check_custom_rules(field)
        if custom_mapping:
            return custom_mapping
        
        # Check special types (dates, times, booleans)
        special_mapping = self._check_special_types(field)
        if special_mapping:
            return special_mapping
        
        # Apply standard rules
        for rule in self.rules:
            if self._matches_rule(field, rule):
                return self._create_mapping_from_rule(field, rule)
        
        # Fallback to String if no rule matches
        return self._create_default_mapping(field)
    
    def _check_custom_rules(self, field: CobolField) -> Optional[TypeMapping]:
        """Check if field matches any custom rules"""
        for rule in self.custom_rules:
            patterns = rule.get("field_name_patterns", [])
            for pattern in patterns:
                if pattern.upper() in field.name.upper():
                    # Custom rule matched
                    rule_id = rule.get("rule_id", rule.get("name", f"custom_{pattern}"))
                    return TypeMapping(
                        rule_id=rule_id,
                        domain_type=rule.get("override_domain_type", "String"),
                        dao_type=rule.get("override_dao_type", "String"),
                        dao_to_domain_conversion=rule.get("dao_to_domain_conversion", ""),
                        domain_to_dao_conversion=rule.get("domain_to_dao_conversion", "{value}"),
                        dao_to_domain_null_safe=rule.get("dao_to_domain_null_safe", "{value}"),
                        domain_to_dao_null_safe=rule.get("domain_to_dao_null_safe", "{value}"),
                        parsing_method=self._get_parsing_method(field),
                        formatting_method=self._get_formatting_method(field),
                        requires_imports=rule.get("requires_import", [])
                    )
        return None
    
    def _check_special_types(self, field: CobolField) -> Optional[TypeMapping]:
        """Check if field matches special types (date, time, boolean)"""
        for type_name, type_config in self.special_types.items():
            # Check naming hints
            naming_hints = type_config.get("naming_hints", [])
            for hint in naming_hints:
                # Use word boundary matching to avoid false positives
                # e.g., "IND" should match "WS-IND" but not "WS-INDEX"
                field_name_upper = field.name.upper()
                hint_upper = hint.upper()
                
                # Check if hint appears as a complete word/segment (separated by - or _)
                # Split field name by - and _ to get segments
                field_segments = field_name_upper.replace('_', '-').split('-')
                
                # Check if hint matches any complete segment
                matches_segment = hint_upper in field_segments
                
                if matches_segment:
                    # Check if PIC clause matches
                    patterns = type_config.get("patterns", [])
                    for pattern in patterns:
                        if self._matches_pic_pattern(field.pic_clause, pattern):
                            return TypeMapping(
                                rule_id=f"special_{type_name}",
                                domain_type=type_config["domain_type"],
                                dao_type=type_config["dao_type"],
                                dao_to_domain_conversion=type_config["conversions"]["dao_to_domain"],
                                domain_to_dao_conversion=type_config["conversions"]["domain_to_dao"],
                                dao_to_domain_null_safe=type_config["conversions"].get("dao_to_domain_null_safe", "{value}"),
                                domain_to_dao_null_safe=type_config["conversions"].get("domain_to_dao_null_safe", "{value}"),
                                parsing_method=self._get_parsing_method(field),
                                formatting_method=self._get_formatting_method(field),
                                requires_imports=type_config.get("requires_import", [])
                            )
        return None
    
    def _matches_rule(self, field: CobolField, rule: Dict[str, Any]) -> bool:
        """Check if field matches a rule's conditions"""
        conditions = rule.get("conditions", {})
        
        # CRITICAL: Check type-specific conditions FIRST to avoid mismatches
        # Alphanumeric fields should NOT match numeric rules
        
        # Check is_alphanumeric (must match if specified)
        if "is_alphanumeric" in conditions:
            if conditions["is_alphanumeric"] != field.is_alphanumeric():
                return False
        
        # Check is_alphabetic (must match if specified)
        if "is_alphabetic" in conditions:
            if conditions["is_alphabetic"] != field.is_alphabetic():
                return False
        
        # Check is_numeric (must match if specified)
        if "is_numeric" in conditions:
            if conditions["is_numeric"] != field.is_numeric():
                return False
        
        # If rule requires alphanumeric but field is numeric, reject
        if conditions.get("is_alphanumeric") and field.is_numeric():
            return False
        
        # If rule requires numeric but field is alphanumeric, reject
        if "has_decimals" in conditions and field.is_alphanumeric():
            return False
        
        # Check pic_contains_any (for edited numerics like Z, +, -, $, comma)
        if "pic_contains_any" in conditions:
            pic_upper = field.pic_clause.upper()
            chars_to_check = conditions["pic_contains_any"]
            if not any(char in pic_upper for char in chars_to_check):
                return False
        
        # Check usage (COMP, COMP-3, etc.)
        if "usage" in conditions:
            if field.usage != conditions["usage"]:
                return False
        
        # Check has_decimals condition
        if "has_decimals" in conditions:
            if conditions["has_decimals"] != field.has_decimals():
                return False
        
        # Check length range
        if "length_min" in conditions and field.length < conditions["length_min"]:
            return False
        if "length_max" in conditions and field.length > conditions["length_max"]:
            return False
        
        return True
    
    def _matches_pic_pattern(self, pic_clause: str, pattern: str) -> bool:
        """Check if PIC clause matches a pattern"""
        # Simple pattern matching (can be enhanced)
        pic_upper = pic_clause.upper()
        pattern_upper = pattern.upper()
        
        # Extract length from PIC clause
        length_match = re.search(r'\((\d+)\)', pic_upper)
        if length_match:
            length = int(length_match.group(1))
            
            # Check pattern like "PIC 9(8)"
            if pattern_upper == f"PIC 9({length})":
                return True
            if pattern_upper == f"PIC X({length})":
                return True
        
        return False
    
    def _create_mapping_from_rule(self, field: CobolField, rule: Dict[str, Any]) -> TypeMapping:
        """Create TypeMapping from a rule"""
        conversions = rule.get("conversions", {})
        
        # Ensure rule_id is available, use name as fallback
        rule_id = rule.get("rule_id", rule.get("name", "unknown_rule"))
        
        return TypeMapping(
            rule_id=rule_id,
            domain_type=rule["domain_type"],
            dao_type=rule["dao_type"],
            dao_to_domain_conversion=conversions.get("dao_to_domain", ""),
            domain_to_dao_conversion=conversions.get("domain_to_dao", "{value}"),
            dao_to_domain_null_safe=conversions.get("dao_to_domain_null_safe", "{value}"),
            domain_to_dao_null_safe=conversions.get("domain_to_dao_null_safe", "{value}"),
            parsing_method=self._get_parsing_method(field),
            formatting_method=self._get_formatting_method(field),
            requires_imports=[]
        )
    
    def _create_default_mapping(self, field: CobolField) -> TypeMapping:
        """Create default mapping (String) when no rule matches"""
        return TypeMapping(
            rule_id="default_string",
            domain_type="String",
            dao_type="String",
            dao_to_domain_conversion="",
            domain_to_dao_conversion="{value}",
            dao_to_domain_null_safe="{value}",
            domain_to_dao_null_safe='{value} == null ? "" : {value}',
            parsing_method="DataSerializationUtils.ebcdicToAscii",
            formatting_method="DataSerializationUtils.asciiToEbcdic",
            requires_imports=[]
        )
    
    def _get_parsing_method(self, field: CobolField) -> str:
        """Get parsing method for field"""
        if field.usage == "COMP":
            return self.parsing_methods.get("binary_comp", {}).get("method", "")
        elif field.usage == "COMP-3":
            return self.parsing_methods.get("packed_comp3", {}).get("method", "")
        elif field.is_numeric():
            return self.parsing_methods.get("numeric_display", {}).get("method", "")
        else:
            return self.parsing_methods.get("alphanumeric", {}).get("method", "")
    
    def _get_formatting_method(self, field: CobolField) -> str:
        """Get formatting method for field"""
        if field.usage == "COMP":
            return self.formatting_methods.get("binary_comp", {}).get("method", "")
        elif field.usage == "COMP-3":
            return self.formatting_methods.get("packed_comp3", {}).get("method", "")
        elif field.is_numeric():
            return self.formatting_methods.get("numeric_display", {}).get("method", "")
        else:
            return self.formatting_methods.get("alphanumeric", {}).get("method", "")
    
    def get_default_value(self, java_type: str) -> str:
        """Get default value for a Java type"""
        defaults = self.config.get("default_values", {})
        return defaults.get(java_type, "null")
    
    def get_required_imports(self, mappings: List[TypeMapping]) -> List[str]:
        """Get all required imports for a list of mappings"""
        imports = set()
        for mapping in mappings:
            imports.update(mapping.requires_imports)
        return sorted(list(imports))


# Example usage
if __name__ == "__main__":
    # Initialize mapper
    mapper = TypeMapper()
    
    # Test cases
    test_fields = [
        CobolField(name="WS-COUNT", pic_clause="PIC 9(3)", length=3, decimals=0),
        CobolField(name="WS-AMOUNT", pic_clause="PIC 9(7)V99", length=9, decimals=2),
        CobolField(name="WS-NAME", pic_clause="PIC X(30)", length=30),
        CobolField(name="WS-DATE", pic_clause="PIC 9(8)", length=8),
        CobolField(name="WS-FLAG", pic_clause="PIC X(1)", length=1),
    ]
    
    print("Type Mapping Test Results:")
    print("=" * 80)
    
    for field in test_fields:
        mapping = mapper.get_type_mapping(field)
        print(f"\nField: {field.name} ({field.pic_clause})")
        print(f"  Rule: {mapping.rule_id}")
        print(f"  Domain Type: {mapping.domain_type}")
        print(f"  DAO Type: {mapping.dao_type}")
        print(f"  DAO->Domain: {mapping.dao_to_domain_conversion}")
        print(f"  Domain->DAO: {mapping.domain_to_dao_conversion}")
        print(f"  Parsing: {mapping.parsing_method}")
        print(f"  Formatting: {mapping.formatting_method}")
