import json
import logging
import os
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

    @staticmethod
    def _env_var_name(key_path: str) -> str:
        if key_path.startswith("conversion_engine."):
            suffix = key_path[len("conversion_engine.") :].replace(".", "_").upper()
            return f"CONVERSION_ENGINE_{suffix}"
        return f"CONVERSION_{key_path.replace('.', '_').upper()}"

    @staticmethod
    def _convert_env_value(value: str) -> Any:
        lowered = value.lower()
        if lowered in {"true", "false"}:
            return lowered == "true"
        try:
            if "." in value:
                return float(value)
            return int(value)
        except ValueError:
            return value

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
        env_var = self._env_var_name(key_path)
        if env_var in os.environ:
            return self._convert_env_value(os.environ[env_var])

        keys = key_path.split(".")
        val = self._data
        for k in keys:
            if not isinstance(val, dict) or k not in val:
                return DEFAULTS.get(key_path, default)
            val = val[k]
        return val
