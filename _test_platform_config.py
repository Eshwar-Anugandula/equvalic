"""Quick verification of shared/platform_config.py"""
from shared.platform_config import PlatformConfig, DEFAULTS
from pathlib import Path
import logging

logging.basicConfig(level=logging.WARNING)

# Test 1: Load from existing platform_config.json
config = PlatformConfig.load()
print("=== Test 1: Load from existing config file ===")
assert config.get("conversion_engine.port") == 8001
assert config.get("conversion_engine.base_url") == "http://localhost:8001"
assert config.get("conversion_engine.auto_start") is True
assert config.get("conversion_engine.startup_timeout_seconds") == 30
assert config.get("conversion_engine.health_check_interval_seconds") == 30
assert config.get("conversion_engine.health_check_max_failures") == 3
assert config.get("file_lock.timeout_seconds") == 10
assert config.get("file_lock.max_retries") == 3
assert config.get("retry.max_attempts") == 2
assert config.get("retry.base_delay_seconds") == 1.0
assert config.get("pipeline.auto_validate_artifacts") is True
assert config.get("sse.fallback_poll_interval_seconds") == 5
assert config.get("schemas_dir") == "shared/schemas"
print("All 13 config values loaded correctly")

# Test 2: DEFAULTS has exactly 13 entries
print("\n=== Test 2: DEFAULTS count ===")
assert len(DEFAULTS) == 13, f"Expected 13 defaults, got {len(DEFAULTS)}"
print(f"DEFAULTS has {len(DEFAULTS)} entries - correct")

# Test 3: Empty config falls back to defaults
print("\n=== Test 3: Empty config falls back to defaults ===")
empty_config = PlatformConfig({})
assert empty_config.get("conversion_engine.port") == 8001
assert empty_config.get("file_lock.timeout_seconds") == 10
assert empty_config.get("schemas_dir") == "shared/schemas"
print("Defaults work correctly for empty config")

# Test 4: Unknown key with custom default
print("\n=== Test 4: Unknown key with custom default ===")
assert empty_config.get("nonexistent.key", "my_default") == "my_default"
assert empty_config.get("nonexistent.key") is None
print("Custom defaults work correctly")

# Test 5: Missing config file logs warning and uses defaults
print("\n=== Test 5: Missing config file ===")
missing_config = PlatformConfig.load(Path("/tmp/nonexistent_config_12345.json"))
assert missing_config.get("conversion_engine.port") == 8001
print("Missing file falls back to defaults correctly")

# Test 6: Nested key traversal works
print("\n=== Test 6: Partial key match falls back to default ===")
partial_config = PlatformConfig({"conversion_engine": {"port": 9999}})
assert partial_config.get("conversion_engine.port") == 9999
assert partial_config.get("conversion_engine.base_url") == "http://localhost:8001"  # falls back
print("Partial config with fallback works correctly")

print("\n=== ALL TESTS PASSED ===")
