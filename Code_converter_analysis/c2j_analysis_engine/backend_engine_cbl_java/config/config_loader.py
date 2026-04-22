#!/usr/bin/env python3
"""
Configuration Loader for SAS to PySpark Conversion Pipeline
Handles loading configuration from YAML file with environment variable overrides
"""

import os
import yaml
from pathlib import Path
from typing import Any, Dict, Optional, Union
from functools import lru_cache
from dotenv import load_dotenv


class ConfigLoader:
    """Configuration loader with environment variable override support"""
    
    def __init__(self, config_path: Optional[str] = None):
        """
        Initialize the configuration loader
        
        Args:
            config_path: Path to the config.yaml file (optional)
        """
        if config_path is None:
            # Default to config.yaml in the same directory as this file
            config_path = Path(__file__).parent / "config.yaml"
        
        self.config_path = Path(config_path)
        self._config_cache = None
        
        # Load .env file from project root (parent of config directory)
        project_root = self.config_path.parent.parent
        env_path = project_root / ".env"
        if env_path.exists():
            load_dotenv(env_path)
        else:
            # Also try loading from current directory
            load_dotenv()
        
    @lru_cache(maxsize=1)
    def load_config(self) -> Dict[str, Any]:
        """
        Load configuration from YAML file with environment variable overrides
        
        Returns:
            Dictionary containing all configuration values
        """
        if not self.config_path.exists():
            # Try to find config in parent backend_engine directory as fallback
            parent_config = Path(__file__).parent.parent.parent / "backend_engine" / "config" / "config.yaml"
            if parent_config.exists():
                self.config_path = parent_config
            else:
                # Return minimal default config if file doesn't exist
                import warnings
                warnings.warn(
                    f"Configuration file not found: {self.config_path}. Using minimal defaults. "
                    f"Please create a config.yaml file in {Path(__file__).parent}",
                    UserWarning
                )
                return self._get_default_config()
        
        # Load base configuration from YAML
        with open(self.config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f) or {}
        
        # Apply environment variable overrides
        config = self._apply_env_overrides(config)
        
        return config
    
    def _get_default_config(self) -> Dict[str, Any]:
        """Return minimal default configuration when config file is missing"""
        return {
            "llm": {
                "provider": "openai",
                "models": {
                    "openai": {"model_name": "gpt-4o"}
                },
                "defaults": {
                    "temperature": 0,
                    "max_retries": 2
                }
            },
            "paths": {
                "base": {
                    "workspace": "conversion_workspace",
                    "output": "conversion_output"
                },
                "patterns": {
                    "converted_suffix": "_converted.java",
                    "ast_json_suffix": "_ast.json"
                }
            },
            "thresholds": {
                "tokens": {
                    "block_token_threshold": 40000
                }
            },
            "java": {
                "package": {
                    "name": "com.company.cobol"
                }
            }
        }
    
    def _apply_env_overrides(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Apply environment variable overrides to configuration
        
        Environment variables should follow the pattern:
        CONVERSION_<SECTION>_<SUBSECTION>_<KEY>
        
        Args:
            config: Base configuration dictionary
            
        Returns:
            Configuration with environment overrides applied
        """
        for env_var, value in os.environ.items():
            if env_var.startswith('CONVERSION_'):
                # Remove 'CONVERSION_' prefix
                var_path = env_var[11:]  # len('CONVERSION_') = 11
                
                # Special handling for nested keys with underscores
                # CONVERSION_SECURITY_API_KEYS_* -> security.api_keys.*
                if var_path.startswith('SECURITY_API_KEYS_'):
                    key_name = var_path.replace('SECURITY_API_KEYS_', '').lower()
                    # Only override if value is not empty (don't override config.yaml with empty env var)
                    env_value = self._convert_env_value(value)
                    if env_value and str(env_value).strip() and str(env_value).strip() != '""':
                        config.setdefault('security', {}).setdefault('api_keys', {})[key_name] = env_value
                # CONVERSION_SECURITY_AZURE_ENDPOINTS_* -> security.azure_endpoints.*
                elif var_path.startswith('SECURITY_AZURE_ENDPOINTS_'):
                    key_name = var_path.replace('SECURITY_AZURE_ENDPOINTS_', '').lower()
                    # Only override if value is not empty (don't override config.yaml with empty env var)
                    env_value = self._convert_env_value(value)
                    if env_value and str(env_value).strip() and str(env_value).strip() != '""':
                        config.setdefault('security', {}).setdefault('azure_endpoints', {})[key_name] = env_value
                # CONVERSION_SECURITY_AWS_* -> security.aws.*
                elif var_path.startswith('SECURITY_AWS_'):
                    key_name = var_path.replace('SECURITY_AWS_', '').lower()
                    config.setdefault('security', {}).setdefault('aws', {})[key_name] = self._convert_env_value(value)
                # CONVERSION_ENGINE_* -> conversion_engine.*
                elif var_path.startswith('ENGINE_'):
                    key_name = var_path.replace('ENGINE_', '', 1).lower()
                    config.setdefault('conversion_engine', {})[key_name] = self._convert_env_value(value)
                else:
                    # Generic parsing for other variables
                    parts = var_path.split('_')
                    if len(parts) >= 2:
                        current = config
                        for part in parts[:-1]:
                            current = current.setdefault(part.lower(), {})
                        key = parts[-1].lower()
                        current[key] = self._convert_env_value(value)
        
        return config
    
    def _convert_env_value(self, value: str) -> Union[str, int, float, bool, list]:
        """
        Convert environment variable string to appropriate Python type
        
        Args:
            value: String value from environment variable
            
        Returns:
            Converted value
        """
        # Handle boolean values
        if value.lower() in ('true', 'false'):
            return value.lower() == 'true'
        
        # Handle numeric values
        try:
            if '.' in value:
                return float(value)
            else:
                return int(value)
        except ValueError:
            pass
        
        # Handle lists (comma-separated)
        if ',' in value:
            return [item.strip() for item in value.split(',')]
        
        # Return as string
        return value
    
    def get(self, key_path: str, default: Any = None) -> Any:
        """
        Get a configuration value using dot notation
        
        Args:
            key_path: Dot-separated path to the config value (e.g., 'security.api_keys.primary')
            default: Default value if key is not found
            
        Returns:
            Configuration value or default
        """
        config = self.load_config()
        keys = key_path.split('.')
        
        current = config
        for key in keys:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return default
        
        return current
    
    def get_section(self, section: str) -> Dict[str, Any]:
        """
        Get an entire configuration section
        
        Args:
            section: Section name (e.g., 'security', 'thresholds')
            
        Returns:
            Configuration section dictionary
        """
        return self.get(section, {})
    
    # Convenience methods for commonly used config sections
    
    def get_security_config(self) -> Dict[str, Any]:
        """Get security configuration (API keys, endpoints)"""
        return self.get_section('security')
    
    def get_llm_config(self) -> Dict[str, Any]:
        """Get LLM configuration (models, defaults)"""
        return self.get_section('llm')
    
    def get_timeout_config(self) -> Dict[str, Any]:
        """Get timeout configuration"""
        return self.get_section('timeouts')
    
    def get_threshold_config(self) -> Dict[str, Any]:
        """Get threshold configuration"""
        return self.get_section('thresholds')
    
    def get_paths_config(self) -> Dict[str, Any]:
        """Get paths configuration"""
        return self.get_section('paths')
    
    def get_pipeline_config(self) -> Dict[str, Any]:
        """Get pipeline configuration"""
        return self.get_section('pipeline')
    
    def get_messages_config(self) -> Dict[str, Any]:
        """Get messages configuration"""
        return self.get_section('messages')
    
    def get_code_formatting_config(self) -> Dict[str, Any]:
        """Get code formatting configuration"""
        return self.get_section('code_formatting')
    
    # Helper methods for specific common configurations
    
    def get_api_key(self, key_type: str = 'primary') -> str:
        """
        Get API key with environment variable fallback
        
        Args:
            key_type: Type of API key ('primary', 'test', 'gpt5')
            
        Returns:
            API key string
        """
        # Try environment variable first
        env_var = f"CONVERSION_SECURITY_API_KEYS_{key_type.upper()}"
        if env_var in os.environ:
            return os.environ[env_var]
        
        # Fall back to config file
        return self.get(f'security.api_keys.{key_type}', '')
    
    def get_azure_endpoint(self, endpoint_type: str = 'primary') -> str:
        """
        Get Azure endpoint URL
        
        Args:
            endpoint_type: Type of endpoint ('primary', 'test', 'gpt5')
            
        Returns:
            Endpoint URL string
        """
        return self.get(f'security.azure_endpoints.{endpoint_type}', '')
    
    def get_token_threshold(self, threshold_type: str = 'decomposition_threshold') -> int:
        """
        Get token threshold value
        
        Args:
            threshold_type: Type of threshold
            
        Returns:
            Token threshold integer
        """
        return self.get(f'thresholds.tokens.{threshold_type}', 40000)
    
    def get_timeout(self, timeout_type: str, category: str = 'ruff') -> int:
        """
        Get timeout value
        
        Args:
            timeout_type: Type of timeout
            category: Timeout category
            
        Returns:
            Timeout in seconds
        """
        return self.get(f'timeouts.{category}.{timeout_type}', 30)
    
    def get_file_pattern(self, pattern_type: str) -> str:
        """
        Get file naming pattern
        
        Args:
            pattern_type: Type of pattern (e.g., 'converted_suffix')
            
        Returns:
            File pattern string
        """
        return self.get(f'paths.patterns.{pattern_type}', '')
    
    def get_status_symbol(self, symbol_type: str) -> str:
        """
        Get status symbol/emoji
        
        Args:
            symbol_type: Type of symbol (e.g., 'success', 'error')
            
        Returns:
            Symbol string
        """
        return self.get(f'messages.status.{symbol_type}', '')


# Global configuration loader instance
_config_loader = None

def get_config_loader() -> ConfigLoader:
    """
    Get global configuration loader instance
    
    Returns:
        ConfigLoader instance
    """
    global _config_loader
    if _config_loader is None:
        _config_loader = ConfigLoader()
    return _config_loader

def get_config(key_path: str, default: Any = None) -> Any:
    """
    Convenience function to get configuration value
    
    Args:
        key_path: Dot-separated path to the config value
        default: Default value if key is not found
        
    Returns:
        Configuration value or default
    """
    return get_config_loader().get(key_path, default)

def get_api_key(key_type: str = 'primary') -> str:
    """Convenience function to get API key"""
    return get_config_loader().get_api_key(key_type)

def get_azure_endpoint(endpoint_type: str = 'primary') -> str:
    """Convenience function to get Azure endpoint"""
    return get_config_loader().get_azure_endpoint(endpoint_type)

def get_token_threshold(threshold_type: str = 'decomposition_threshold') -> int:
    """Convenience function to get token threshold"""
    return get_config_loader().get_token_threshold(threshold_type)

def get_timeout(timeout_type: str, category: str = 'ruff') -> int:
    """Convenience function to get timeout"""
    return get_config_loader().get_timeout(timeout_type, category)

def get_file_pattern(pattern_type: str) -> str:
    """Convenience function to get file pattern"""
    return get_config_loader().get_file_pattern(pattern_type)

def get_status_symbol(symbol_type: str) -> str:
    """Convenience function to get status symbol"""
    return get_config_loader().get_status_symbol(symbol_type)


# Example usage and testing
if __name__ == "__main__":
    # Test the configuration loader
    config_loader = ConfigLoader()
    
    print("[TEST] Testing Configuration Loader...")
    print(f"Token threshold: {config_loader.get_token_threshold()}")
    print(f"API endpoint: {config_loader.get_azure_endpoint()}")
    print(f"Success symbol: {config_loader.get_status_symbol('success')}")
    print(f"Converted file pattern: {config_loader.get_file_pattern('converted_suffix')}")
    
    # Test environment variable override
    os.environ['CONVERSION_THRESHOLDS_TOKENS_DECOMPOSITION_THRESHOLD'] = '50000'
    print(f"Token threshold (with env override): {config_loader.get_token_threshold()}")
    
    print("[OK] Configuration loader test completed!")
