"""
Sanitization Configuration
Configurable settings for code sanitization with semantic validation and confidence scoring.
"""

from typing import Dict, Any

# Sanitization Score Weights
SANITIZATION_SCORE_WEIGHTS = {
    "class_name_fix": 3,           # High severity (structural)
    "import_package_fix": 2,       # Medium severity (architectural)
    "import_class_name_fix": 1,    # Low severity (cosmetic)
    "duplicate_removal": 1,        # Low severity (cleanup)
    "semantic_invention": 5        # Critical severity (hallucination)
}

# Development Configuration
SANITIZATION_CONFIG_DEV = {
    # Semantic Validation
    "semantic_validation_enabled": True,
    "max_invented_symbols": 5,           # Lenient during dev
    "max_hallucinated_symbols": 1,       # Allow some hallucinations in dev
    "fail_fast_mode": "warn",            # Don't block, just warn
    
    # Symbol Registry
    "symbol_registry_enabled": True,
    "preserve_unknown_symbols": False,   # Fix aggressively
    
    # Confidence Scoring
    "confidence_scoring_enabled": True,
    "log_all_fixes": True,               # Verbose logging
    "alert_threshold": 15                # Alert if score > 15
}

# Production Configuration
SANITIZATION_CONFIG_PROD = {
    # Semantic Validation
    "semantic_validation_enabled": True,
    "max_invented_symbols": 3,           # Strict in production
    "max_hallucinated_symbols": 0,       # No hallucinations allowed
    "fail_fast_mode": "fail",            # Block bad output
    
    # Symbol Registry
    "symbol_registry_enabled": True,
    "preserve_unknown_symbols": True,    # Conservative
    
    # Confidence Scoring
    "confidence_scoring_enabled": True,
    "log_all_fixes": False,              # Summary only
    "alert_threshold": 10                # Stricter threshold
}

# Default: Use development config
SANITIZATION_CONFIG = SANITIZATION_CONFIG_DEV

def get_config() -> Dict[str, Any]:
    """Get current sanitization configuration"""
    return SANITIZATION_CONFIG.copy()

def set_config(config: Dict[str, Any]):
    """Set sanitization configuration"""
    global SANITIZATION_CONFIG
    SANITIZATION_CONFIG = config

def use_dev_config():
    """Switch to development configuration"""
    global SANITIZATION_CONFIG
    SANITIZATION_CONFIG = SANITIZATION_CONFIG_DEV

def use_prod_config():
    """Switch to production configuration"""
    global SANITIZATION_CONFIG
    SANITIZATION_CONFIG = SANITIZATION_CONFIG_PROD
