"""
Row Mapper Generator - Generates Spring JDBC RowMapper classes
"""

from utils.naming_utils import NamingUtils


class RowMapperGenerator:
    """Generates Spring JDBC RowMapper classes for DTOs"""
    
    def __init__(self, template_renderer, config: dict):
        """
        Initialize row mapper generator
        
        Args:
            template_renderer: Template renderer instance
            config: Generation configuration
        """
        self.template = template_renderer
        self.config = config
        self.naming = NamingUtils()
    
    def generate_row_mapper(self, dto_def: dict, dto_package: str, 
                           mapper_package: str) -> str:
        """
        Generate RowMapper class for DTO
        
        Args:
            dto_def: DTO definition
            dto_package: Package where DTO is located
            mapper_package: Package for mapper class
        
        Returns:
            Java class content
        """
        # Convert columns to field mappings
        field_mappings = []
        for col in dto_def['columns']:
            # Handle both string columns (legacy) and dict columns (new)
            if isinstance(col, str):
                # Legacy format
                java_name = self.naming.to_camel_case(col)
                java_type = self._infer_type_from_column(col)
                column_name = col
            else:
                # New format: column is a dict
                java_name = col.get('java_name', self.naming.to_camel_case(col['name']))
                java_type = col.get('type', 'String')
                column_name = col['name']
            
            # Determine ResultSet getter method
            rs_method = self._get_resultset_method(java_type)
            
            field_mappings.append({
                'field_name': java_name,
                'column_name': column_name,
                'rs_method': rs_method,
                'setter_method': f"set{self.naming.to_pascal_case(column_name)}"
            })
        
        context = {
            'package': mapper_package,
            'dto_package': dto_package,
            'dto_class': dto_def['class_name'],
            'mapper_class': dto_def['class_name'] + 'RowMapper',
            'field_mappings': field_mappings
        }
        
        return self.template.render('mapper/row_mapper.java.j2', context)
    
    def _infer_type_from_column(self, column_name: str) -> str:
        """Infer Java type from column name"""
        col_upper = column_name.upper()
        
        if 'DATE' in col_upper:
            return 'java.time.LocalDate'
        elif 'TIME' in col_upper:
            return 'java.time.LocalTime'
        elif 'AMOUNT' in col_upper or 'RATE' in col_upper or 'SALES' in col_upper:
            return 'java.math.BigDecimal'
        elif 'COUNT' in col_upper or 'QTY' in col_upper:
            return 'Integer'
        else:
            return 'String'
    
    def _get_resultset_method(self, java_type: str) -> str:
        """Get appropriate ResultSet getter method for Java type"""
        type_to_method = {
            'String': 'getString',
            'Integer': 'getInt',
            'Long': 'getLong',
            'java.math.BigDecimal': 'getBigDecimal',
            'java.time.LocalDate': 'getDate',  # Will need conversion
            'java.time.LocalTime': 'getTime',  # Will need conversion
            'Boolean': 'getBoolean',
            'Double': 'getDouble'
        }
        
        return type_to_method.get(java_type, 'getString')
