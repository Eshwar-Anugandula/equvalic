"""
Enhanced Type Mapper
Provides consistent type mapping between DAO and Domain layers.
"""

from typing import Dict, Any

class EnhancedTypeMapper:
    """Provides consistent type conversions between layers."""
    
    def __init__(self):
        self.dao_to_domain_conversions = {
            'BigDecimal': {
                'String': lambda var: f'{var}.toPlainString()',
                'Integer': lambda var: f'{var}.intValue()',
                'Long': lambda var: f'{var}.longValue()',
                'Double': lambda var: f'{var}.doubleValue()'
            }
        }
        
        self.domain_to_dao_conversions = {
            'String': {
                'BigDecimal': lambda var: f'({var} != null && !{var}.isEmpty() ? new BigDecimal({var}) : BigDecimal.ZERO)'
            },
            'Integer': {
                'BigDecimal': lambda var: f'BigDecimal.valueOf({var} != null ? {var} : 0)'
            },
            'Long': {
                'BigDecimal': lambda var: f'BigDecimal.valueOf({var} != null ? {var} : 0L)'
            }
        }
    
    def get_dao_to_domain_conversion(self, dao_type: str, domain_type: str, variable: str) -> str:
        """Get conversion code from DAO type to Domain type."""
        if dao_type in self.dao_to_domain_conversions:
            if domain_type in self.dao_to_domain_conversions[dao_type]:
                return self.dao_to_domain_conversions[dao_type][domain_type](variable)
        return variable  # No conversion needed
    
    def get_domain_to_dao_conversion(self, domain_type: str, dao_type: str, variable: str) -> str:
        """Get conversion code from Domain type to DAO type."""
        if domain_type in self.domain_to_dao_conversions:
            if dao_type in self.domain_to_dao_conversions[domain_type]:
                return self.domain_to_dao_conversions[domain_type][dao_type](variable)
        return variable  # No conversion needed
