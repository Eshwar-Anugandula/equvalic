"""
DTO Generator - Generates Data Transfer Objects from SQL SELECT statements
and BMS map DTOs from unified/bms_maps.json.
"""

import re
from utils.naming_utils import NamingUtils


class DtoGenerator:
    """Generates DTO classes from SQL cursor definitions"""
    
    def __init__(self, template_renderer, config: dict):
        """
        Initialize DTO generator
        
        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
        self.naming = NamingUtils()
    
    def generate_dto(self, dto_def: dict, package: str) -> str:
        """
        Generate DTO class from definition
        
        Args:
            dto_def: DTO definition from SQL analyzer
            package: Java package
        
        Returns:
            Java class content
        """
        # Convert columns to fields
        fields = []
        for col in dto_def['columns']:
            # Handle both string columns (legacy) and dict columns (new)
            if isinstance(col, str):
                # Legacy format: column is just a string
                field = {
                    'name': self.naming.to_camel_case(col),
                    'type': self._infer_type_from_column(col),
                    'column_name': col
                }
            else:
                # New format: column is a dict with name, java_name, type
                field = {
                    'name': col.get('java_name', self.naming.to_camel_case(col['name'])),
                    'type': col.get('type', 'String'),
                    'column_name': col['name']
                }
            fields.append(field)
        
        context = {
            'package': package,
            'class_name': dto_def['class_name'],
            'fields': fields,
            'source_sql': dto_def.get('source_sql', '')
        }
        
        return self.template.render('dto/simple_dto.java.j2', context)
    
    def _infer_type_from_column(self, column_name: str) -> str:
        """Infer Java type from column name"""
        col_upper = column_name.upper()
        
        # Type inference rules
        if 'DATE' in col_upper:
            return 'java.time.LocalDate'
        elif 'TIME' in col_upper:
            return 'java.time.LocalTime'
        elif 'AMOUNT' in col_upper or 'RATE' in col_upper or 'SALES' in col_upper or 'PRICE' in col_upper:
            return 'java.math.BigDecimal'
        elif 'COUNT' in col_upper or 'QTY' in col_upper or 'QUANTITY' in col_upper or 'NUM' in col_upper:
            return 'Integer'
        elif 'ID' in col_upper or 'CODE' in col_upper or 'NAME' in col_upper or 'DESC' in col_upper:
            return 'String'
        else:
            # Default to String
            return 'String'

    # -------------------------------------------------------------------------
    # BMS map DTOs (from unified/bms_maps.json) for REST contract quality
    # -------------------------------------------------------------------------

    def _bms_field_to_java(self, raw_field) -> dict:
        """
        Convert a BMS field (string or dict) to Java field info with validation.
        Supports: "FIELD-NAME", or {"name": "X", "length": 10, "pic": "X(10)"}
        """
        if isinstance(raw_field, str):
            name = raw_field.strip()
            return {
                "bms_name": name,
                "name": self.naming.to_camel_case(name),
                "type": "String",
                "max_length": None,
                "min_length": None,
                "required": False,
            }
        name = (raw_field.get("name") or raw_field.get("field_name") or "").strip()
        if not name:
            return None
        java_name = (raw_field.get("java_name") or "").strip()
        if not java_name:
            java_name = self.naming.to_camel_case(name)
        length = raw_field.get("length") or raw_field.get("size")
        pic = (raw_field.get("pic") or raw_field.get("picture") or "").strip().upper()
        if length is None and pic:
            m = re.search(r"X\((\d+)\)|9\((\d+)\)|S9\(\d+\)V9\((\d+)\)|9\((\d+)\)V9\((\d+)\)", pic)
            if m:
                length = next(int(g) for g in m.groups() if g is not None)
        java_type = "String"
        if pic.startswith("9") and "V" not in pic and length is not None:
            if length and length <= 4:
                java_type = "Integer"
            elif length and length <= 9:
                java_type = "Long"
            else:
                java_type = "BigDecimal"
        elif "V" in pic or "S9" in pic:
            java_type = "BigDecimal"
        return {
            "bms_name": name,
            "name": java_name,
            "type": java_type,
            "max_length": int(length) if length is not None else None,
            "min_length": None,
            "required": bool(raw_field.get("required", False)),
        }

    def generate_bms_dto(self, map_name: str, mapset_name: str, raw_fields: list, package: str) -> str:
        """
        Generate a validated DTO class for one BMS map (REST request/response contract).
        """
        fields = []
        for raw in raw_fields or []:
            f = self._bms_field_to_java(raw)
            if f:
                fields.append(f)
        class_name = f"{self.naming.to_pascal_case(map_name)}MapDto"
        context = {
            "package": package,
            "class_name": class_name,
            "map_name": map_name,
            "mapset_name": mapset_name,
            "fields": fields,
        }
        return self.template.render("dto/bms_dto.java.j2", context)
