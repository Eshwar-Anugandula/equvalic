"""Simple LLM Configuration Loader"""
import os
import yaml
from pathlib import Path

_config_cache = None

def load_config():
    """Load LLM configuration"""
    global _config_cache
    if _config_cache:
        return _config_cache
    
    config_file = Path(__file__).parent / "llm_config.yaml"
    with open(config_file, 'r') as f:
        _config_cache = yaml.safe_load(f) or {}
    return _config_cache

def get_config(key, default=None):
    """Get config value with environment variable override"""
    # Check environment variable first
    env_key = f"LLM_{key.replace('.', '_').upper()}"
    env_value = os.getenv(env_key)
    if env_value:
        return env_value
    
    # Get from config file
    config = load_config()
    keys = key.split('.')
    value = config
    for k in keys:
        if isinstance(value, dict) and k in value:
            value = value[k]
        else:
            return default
    return value
