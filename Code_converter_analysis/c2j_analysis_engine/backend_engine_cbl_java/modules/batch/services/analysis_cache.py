"""
Content-Hash Analysis Cache

Hashes each source file's content (SHA-256). On re-analysis, unchanged files
skip the full Parse → IR → Summary pipeline and reuse previous artifacts.

Cache manifest is stored as `analysis_cache.json` inside the project output
directory so it persists across runs for the same project.
"""
import hashlib
import json
import logging
from pathlib import Path
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)

CACHE_FILENAME = "analysis_cache.json"


def _hash_content(content: str) -> str:
    """SHA-256 hex digest of file content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class AnalysisCache:
    """Per-project content-hash cache for COBOL analysis artifacts."""

    def __init__(self, output_dir: Path):
        self._path = output_dir / "analysis" / CACHE_FILENAME
        self._entries: Dict[str, dict] = {}
        self._load()

    # ── persistence ──────────────────────────────────────────────────

    def _load(self):
        if self._path.exists():
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._entries = data.get("files", {})
                logger.info(f"[Cache] Loaded {len(self._entries)} entries from {self._path}")
            except Exception as e:
                logger.warning(f"[Cache] Could not load cache: {e}")
                self._entries = {}
        else:
            self._entries = {}

    def save(self):
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "files": self._entries}, f, indent=2)
        except Exception as e:
            logger.warning(f"[Cache] Could not save cache: {e}")

    # ── lookup / store ───────────────────────────────────────────────

    def lookup(
        self, program_stem: str, content: str, output_dir: Path
    ) -> Optional[Dict[str, Path]]:
        """
        Check if a program's content matches the cached hash AND all
        previously-produced artifacts still exist on disk.

        Returns:
            dict with 'ir_path' and 'ast_path' Path objects if cache hit,
            None otherwise.
        """
        content_hash = _hash_content(content)
        entry = self._entries.get(program_stem)

        if not entry or entry.get("hash") != content_hash:
            return None

        # Verify artifacts still exist on disk
        ir_path = Path(entry["ir_path"]) if entry.get("ir_path") else None
        ast_path = Path(entry["ast_path"]) if entry.get("ast_path") else None

        if ir_path and ir_path.exists() and ast_path and ast_path.exists():
            logger.info(f"[Cache] HIT  {program_stem} (hash={content_hash[:12]}…)")
            return {"ir_path": ir_path, "ast_path": ast_path}

        # Artifacts missing — treat as miss
        logger.info(f"[Cache] MISS {program_stem} (artifacts deleted)")
        return None

    def store(
        self,
        program_stem: str,
        content: str,
        ir_path: Path,
        ast_path: Path,
    ):
        """Record a successful analysis result in the cache."""
        self._entries[program_stem] = {
            "hash": _hash_content(content),
            "ir_path": str(ir_path),
            "ast_path": str(ast_path),
        }
