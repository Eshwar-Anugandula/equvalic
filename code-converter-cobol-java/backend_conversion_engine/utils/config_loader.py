"""
Centralized configuration loader for the conversion engine.
Provides type-safe access to configuration values with fallback defaults.
"""

import yaml
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)


class ConfigLoader:
    """
    Centralized configuration loader that provides type-safe access
    to all configuration values with sensible defaults.
    """
    
    _instance: Optional['ConfigLoader'] = None
    _config: Dict[str, Any] = {}
    
    def __new__(cls, config_path: Optional[Path] = None):
        """Singleton pattern to ensure consistent config across the application"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self, config_path: Optional[Path] = None):
        """
        Initialize the config loader.
        
        Args:
            config_path: Path to generation_config.yaml (optional)
        """
        if self._initialized and not config_path:
            return
            
        if config_path is None:
            config_path = Path(__file__).parent.parent / "config" / "generation_config.yaml"
        
        self._load_config(config_path)
        self._initialized = True
    
    def _load_config(self, config_path: Path) -> None:
        """Load configuration from YAML file"""
        try:
            with open(config_path, 'r') as f:
                self._config = yaml.safe_load(f) or {}
            logger.info(f"Loaded configuration from {config_path}")
        except FileNotFoundError:
            logger.warning(f"Configuration file not found: {config_path}. Using defaults.")
            self._config = {}
        except yaml.YAMLError as e:
            logger.error(f"Error parsing configuration file: {e}. Using defaults.")
            self._config = {}
    
    def reload(self, config_path: Optional[Path] = None) -> None:
        """Reload configuration from file"""
        if config_path is None:
            config_path = Path(__file__).parent.parent / "config" / "generation_config.yaml"
        self._load_config(config_path)
    
    @classmethod
    def reset(cls) -> None:
        """Reset the singleton instance (useful for testing)"""
        cls._instance = None
    
    # ========== Package Configuration ==========
    
    @property
    def base_package(self) -> str:
        """Get the base package for the project"""
        return self._config.get('packages', {}).get('base_package', 
               self._config.get('project', {}).get('group_id', 'com.company.cobol'))
    
    @property
    def shared_package(self) -> str:
        """Get the shared module package"""
        pkg = self._config.get('packages', {}).get('shared_package', 'com.company.shared')
        return pkg.replace('${base_package}', self.base_package)
    
    @property
    def entity_package(self) -> str:
        """Get the entity/model package"""
        pkg = self._config.get('packages', {}).get('entity_package', f'{self.shared_package}.model')
        return pkg.replace('${shared_package}', self.shared_package)
    
    @property
    def dto_package(self) -> str:
        """Get the DTO package"""
        pkg = self._config.get('packages', {}).get('dto_package', f'{self.shared_package}.dto')
        return pkg.replace('${shared_package}', self.shared_package)
    
    @property
    def repository_package(self) -> str:
        """Get the repository package"""
        pkg = self._config.get('packages', {}).get('repository_package', f'{self.shared_package}.repository')
        return pkg.replace('${shared_package}', self.shared_package)
    
    @property
    def main_service_package(self) -> str:
        """Get the main module service package"""
        pkg = self._config.get('packages', {}).get('main_service_package', f'{self.base_package}.main.service')
        return pkg.replace('${base_package}', self.base_package)
    
    @property
    def util_service_package(self) -> str:
        """Get the util module service package"""
        pkg = self._config.get('packages', {}).get('util_service_package', f'{self.base_package}.util.service')
        return pkg.replace('${base_package}', self.base_package)
    
    @property
    def exception_package(self) -> str:
        """Get the exception package"""
        pkg = self._config.get('packages', {}).get('exception_package', f'{self.shared_package}.exception')
        return pkg.replace('${shared_package}', self.shared_package)
    
    # ========== Module Configuration ==========
    
    @property
    def main_module(self) -> str:
        """Get the main module name"""
        return self._config.get('modules', {}).get('main_module', 'main-module')
    
    @property
    def shared_module(self) -> str:
        """Get the shared module name"""
        return self._config.get('modules', {}).get('shared_module', 'shared-module')
    
    @property
    def util_module(self) -> str:
        """Get the util module name"""
        return self._config.get('modules', {}).get('util_module', 'util-module')
    
    # ========== Pattern Configuration ==========
    
    @property
    def primary_key_patterns(self) -> List[str]:
        """Get patterns for identifying primary key fields"""
        return self._config.get('patterns', {}).get('primary_key_patterns', 
               ['id', 'number', 'key', 'code', 'no', 'num'])
    
    @property
    def searchable_patterns(self) -> List[str]:
        """Get patterns for identifying searchable/queryable fields"""
        return self._config.get('patterns', {}).get('searchable_patterns',
               ['name', 'number', 'code', 'status', 'type', 'account', 'customer'])
    
    @property
    def amount_patterns(self) -> List[str]:
        """Get patterns for identifying monetary/amount fields"""
        return self._config.get('patterns', {}).get('amount_patterns',
               ['amount', 'balance', 'total', 'price', 'cost', 'fee', 'interest', 'payment'])
    
    @property
    def date_patterns(self) -> List[str]:
        """Get patterns for identifying date fields"""
        return self._config.get('patterns', {}).get('date_patterns',
               ['date', 'dt', 'dob', 'opened', 'closed', 'created', 'updated'])
    
    @property
    def time_patterns(self) -> List[str]:
        """Get patterns for identifying time fields"""
        return self._config.get('patterns', {}).get('time_patterns',
               ['time', 'tm', 'timestamp'])
    
    @property
    def flag_patterns(self) -> List[str]:
        """Get patterns for identifying boolean/flag fields"""
        return self._config.get('patterns', {}).get('flag_patterns',
               ['flag', 'ind', 'sw', 'indicator', 'switch', 'is_', 'has_'])
    
    # ========== SQL Reserved Words ==========
    
    @property
    def sql_reserved_words(self) -> set:
        """Get SQL reserved words that need escaping"""
        words = self._config.get('sql_reserved_words', [
            'order', 'user', 'date', 'table', 'index', 'key', 'value',
            'group', 'level', 'option', 'type', 'status', 'comment',
            'select', 'from', 'where', 'and', 'or', 'not', 'null',
            'true', 'false', 'constraint', 'primary', 'foreign', 'references'
        ])
        return set(words)
    
    # ========== Generation Configuration ==========
    
    @property
    def use_lombok(self) -> bool:
        """Whether to use Lombok annotations"""
        return self._config.get('generation', {}).get('use_lombok', True)
    
    @property
    def generate_tests(self) -> bool:
        """Whether to generate test classes"""
        return self._config.get('generation', {}).get('generate_tests', True)
    
    @property
    def generate_controllers(self) -> bool:
        """Whether to generate REST controllers"""
        return self._config.get('generation', {}).get('generate_controllers', False)
    
    @property
    def enable_business_logic_validation(self) -> bool:
        """Whether to enable business logic validation"""
        return self._config.get('generation', {}).get('enable_business_logic_validation', True)
    
    @property
    def max_generation_retries(self) -> int:
        """Maximum number of generation retries"""
        return self._config.get('generation', {}).get('max_generation_retries', 2)
    
    @property
    def validation_score_threshold(self) -> float:
        """Minimum validation score threshold"""
        return self._config.get('generation', {}).get('validation_score_threshold', 70.0)
    
    @property
    def max_healing_attempts(self) -> int:
        """Maximum compilation healing attempts"""
        return self._config.get('generation', {}).get('compilation', {}).get('max_healing_attempts', 3)
    
    # ========== LLM Configuration ==========
    
    @property
    def llm_model(self) -> str:
        """Get the LLM model to use"""
        return self._config.get('generation', {}).get('llm', {}).get('model', 'gpt-4')
    
    @property
    def llm_temperature(self) -> float:
        """Get the LLM temperature"""
        return self._config.get('generation', {}).get('llm', {}).get('temperature', 0.1)
    
    # ========== Helper Methods ==========
    
    def is_sql_reserved(self, word: str) -> bool:
        """Check if a word is a SQL reserved word"""
        return word.lower() in self.sql_reserved_words
    
    def escape_sql_reserved(self, name: str) -> str:
        """Escape a name if it's a SQL reserved word by appending underscore"""
        base_name = name.replace('-', '_').lower()
        if self.is_sql_reserved(base_name):
            return f"{base_name}_"
        return base_name
    
    def matches_pattern(self, field_name: str, patterns: List[str]) -> bool:
        """Check if a field name matches any of the given patterns"""
        field_lower = field_name.lower()
        for pattern in patterns:
            if pattern in field_lower:
                return True
        return False
    
    def is_primary_key_field(self, field_name: str) -> bool:
        """Check if a field looks like a primary key based on naming patterns"""
        return self.matches_pattern(field_name, self.primary_key_patterns)
    
    def is_searchable_field(self, field_name: str) -> bool:
        """Check if a field should be searchable based on naming patterns"""
        return self.matches_pattern(field_name, self.searchable_patterns)
    
    def is_amount_field(self, field_name: str) -> bool:
        """Check if a field is a monetary amount based on naming patterns"""
        return self.matches_pattern(field_name, self.amount_patterns)
    
    def is_date_field(self, field_name: str) -> bool:
        """Check if a field is a date based on naming patterns"""
        return self.matches_pattern(field_name, self.date_patterns)
    
    def is_time_field(self, field_name: str) -> bool:
        """Check if a field is a time based on naming patterns"""
        return self.matches_pattern(field_name, self.time_patterns)
    
    def is_flag_field(self, field_name: str) -> bool:
        """Check if a field is a boolean flag based on naming patterns"""
        return self.matches_pattern(field_name, self.flag_patterns)
    
    def get_raw_config(self) -> Dict[str, Any]:
        """Get the raw configuration dictionary (for backward compatibility)"""
        return self._config.copy()


# Convenience function to get a singleton instance
def get_config(config_path: Optional[Path] = None) -> ConfigLoader:
    """Get the singleton ConfigLoader instance"""
    return ConfigLoader(config_path)
