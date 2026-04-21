import json
import logging
from pathlib import Path
from typing import Any, Optional

DEFAULTS = {
    "conversion_engine.port": 8001,
    "conversion_engine.base_url": "http://localhost:8001",
    "conversion_engine.auto_start": True,
    "conversion_engine.startup_timeout_seconds": 30,
    "conversion_engine.health_check_interval_seconds": 30,
    "conversion_engine.health_check_max_failures": 3,
    "file_lock.timeout_seconds": 10,
    "file_lock.max_retries": 3,
    "retry.max_attempts": 2,
    "retry.base_delay_seconds": 1.0,
    "pipeline.auto_validate_artifacts": True,
    "sse.fallback_poll_interval_seconds": 5,
    "schemas_dir": "shared/schemas",
}


class PlatformConfig:
    def __init__(self, data: dict):
        self._data = data

    @classmethod
    def load(cls, config_path: Optional[Path] = None) -> "PlatformConfig":
        path = config_path or (Path(__file__).parent.parent / "platform_config.json")
        if not path.exists():
            logging.warning(f"platform_config.json not found at {path}. Using defaults.")
            return cls({})
        with open(path) as f:
            data = json.load(f)
        return cls(data)

    def get(self, key_path: str, default: Any = None) -> Any:
        keys = key_path.split(".")
        val = self._data
        for k in keys:
            if not isinstance(val, dict) or k not in val:
                return DEFAULTS.get(key_path, default)
            val = val[k]
        return val
