"""
Run the FastAPI conversion API with uvicorn.

Use this instead of ``uvicorn api.app:app`` when your shell cwd is not
``backend_conversion_engine/`` — the reloader subprocess needs ``api`` on
PYTHONPATH, which this script sets from ``__file__`` (works from any cwd).

Usage:
  python run_uvicorn.py
  python run_uvicorn.py --port 8001 --reload
  python path/to/backend_conversion_engine/run_uvicorn.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_ENGINE_ROOT = Path(__file__).resolve().parent


def _ensure_import_path() -> None:
    root_s = str(_ENGINE_ROOT)
    if root_s not in sys.path:
        sys.path.insert(0, root_s)
    # So WatchFiles / multiprocessing child re-imports find ``api``
    sep = os.pathsep
    existing = os.environ.get("PYTHONPATH", "")
    parts = [p for p in existing.split(sep) if p]
    if root_s not in parts:
        os.environ["PYTHONPATH"] = root_s if not existing else root_s + sep + existing


def main() -> None:
    _ensure_import_path()

    import uvicorn

    parser = argparse.ArgumentParser(description="Conversion engine FastAPI (uvicorn)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--reload", action="store_true", default=True)
    parser.add_argument("--no-reload", action="store_true", help="Disable autoreload")
    args = parser.parse_args()
    reload = args.reload and not args.no_reload

    uvicorn.run(
        "api.app:app",
        host=args.host,
        port=args.port,
        reload=reload,
        # Ensures ``import api`` works in the reload worker (same as ``--app-dir`` CLI)
        app_dir=str(_ENGINE_ROOT),
        reload_dirs=[str(_ENGINE_ROOT)] if reload else None,
    )


if __name__ == "__main__":
    main()
