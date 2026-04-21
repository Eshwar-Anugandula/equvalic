"""
Write-through IR Cache

Eliminates redundant IR file reads across pipeline stages by caching loaded
IR data in memory. When IR data is updated, the cache writes through to disk
to keep the file system in sync.

Usage:
    cache = IRCache()
    cache.populate(irs)           # bulk-load after Stage 2
    data = cache.get(ir_path)     # returns cached or loads from disk
    cache.put(ir_path, data)      # updates cache + writes to disk
"""

import hashlib
import json
import threading
from pathlib import Path
from typing import Any, Dict

from utils.system_logging import SystemLogger

logger = SystemLogger("utils.ir_cache")

# Sharded locks reduce contention when many workers hit the cache in parallel (Stage 3/6).
_IR_SHARDS = 16


class IRCache:
    """Write-through cache for IR JSON files.

    Keyed by resolved absolute path so that different Path objects
    pointing to the same file hit the same cache entry.
    """

    def __init__(self) -> None:
        self._cache: Dict[str, Dict[str, Any]] = {}  # resolved-path-str -> data
        self._locks = tuple(threading.Lock() for _ in range(_IR_SHARDS))

    def _shard_lock(self, key: str) -> threading.Lock:
        h = int(hashlib.md5(key.encode("utf-8"), usedforsecurity=False).hexdigest(), 16)
        return self._locks[h % _IR_SHARDS]

    # ------------------------------------------------------------------
    # Core API
    # ------------------------------------------------------------------

    def get(self, path: Path) -> Dict[str, Any]:
        """Return IR data for *path*, loading from disk on first access."""
        key = self._key(path)
        lock = self._shard_lock(key)
        with lock:
            if key not in self._cache:
                with open(path, "r", encoding="utf-8") as fh:
                    self._cache[key] = json.load(fh)
            return self._cache[key]

    def put(self, path: Path, data: Dict[str, Any]) -> None:
        """Update the cached entry **and** write *data* to disk (thread-safe)."""
        key = self._key(path)
        lock = self._shard_lock(key)
        with lock:
            self._cache[key] = data
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)

    # ------------------------------------------------------------------
    # Bulk helpers
    # ------------------------------------------------------------------

    def populate(self, ir_paths: Dict[str, Path]) -> None:
        """Eagerly load every IR listed in *ir_paths* (stem -> Path mapping)."""
        for _stem, path in ir_paths.items():
            if path and Path(path).exists():
                self.get(Path(path))

    # ------------------------------------------------------------------
    # Convenience
    # ------------------------------------------------------------------

    def __contains__(self, path: Path) -> bool:
        return self._key(path) in self._cache

    def __len__(self) -> int:
        return len(self._cache)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _key(path: Path) -> str:
        return str(Path(path).resolve())
