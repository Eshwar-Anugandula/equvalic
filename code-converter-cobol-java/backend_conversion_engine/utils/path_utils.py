"""
Shared path utilities for Windows long path handling.

Centralizes the fix_long_path / safe_read_text / safe_write_text / safe_exists /
safe_mkdir helpers that were previously copy-pasted across multiple modules.
"""

import logging
import os
from pathlib import Path
from typing import Union

logger = logging.getLogger(__name__)


def _ensure_path(path: Union[str, Path]) -> Path:
    """Coerce *path* to a ``pathlib.Path`` if it isn't one already."""
    return path if isinstance(path, Path) else Path(path)


def fix_long_path(path: Union[str, Path]) -> Path:
    """
    Fix Windows long path issues by adding \\\\?\\ prefix if needed.

    Windows has a MAX_PATH limit of 260 characters.  Using the \\\\?\\ prefix
    allows paths up to 32,767 characters.

    Accepts both ``str`` and ``pathlib.Path`` inputs.
    """
    path = _ensure_path(path)

    if os.name != 'nt':
        return path

    try:
        abs_path = path.resolve()
    except Exception:
        # Fallback to .absolute() which doesn't touch the disk —
        # pure string manipulation, so it basically never fails.
        # This still allows the length check below to work correctly.
        abs_path = path.absolute()

    path_str = str(abs_path)

    if len(path_str) >= 250 and not path_str.startswith('\\\\?\\'):
        # Handle UNC paths vs regular paths
        if path_str.startswith('\\\\'):
            return Path('\\\\?\\UNC\\' + path_str[2:])
        return Path('\\\\?\\' + path_str)

    return abs_path


def safe_mkdir(dir_path: Union[str, Path], parents: bool = True, exist_ok: bool = True) -> None:
    """Safely create directory, handling Windows long paths."""
    dir_path = _ensure_path(dir_path)
    fixed_path = fix_long_path(dir_path)
    try:
        fixed_path.mkdir(parents=parents, exist_ok=exist_ok)
    except OSError as e:
        if not fixed_path.exists():
            logger.warning(f"Failed to create directory {dir_path}, trying parent-by-parent: {e}")
            current = fixed_path
            parts_to_create = []
            while not current.exists() and current != current.parent:
                parts_to_create.append(current)
                current = current.parent
            for part in reversed(parts_to_create):
                try:
                    fix_long_path(part).mkdir(exist_ok=True)
                except OSError as e2:
                    logger.error(f"Failed to create directory {part}: {e2}")
                    raise


def safe_read_text(file_path: Union[str, Path], encoding: str = 'utf-8') -> str:
    """Safely read text from a file, handling Windows long paths."""
    return fix_long_path(file_path).read_text(encoding=encoding)


def safe_write_text(file_path: Union[str, Path], content: str, encoding: str = 'utf-8') -> None:
    """Safely write text to a file, handling Windows long paths and creating parent dirs."""
    file_path = _ensure_path(file_path)
    safe_mkdir(file_path.parent, parents=True, exist_ok=True)
    fixed_path = fix_long_path(file_path)
    try:
        fixed_path.write_text(content, encoding=encoding)
    except OSError as e:
        logger.error(f"Failed to write file {file_path}: {e}")
        raise


def safe_open(file_path: Union[str, Path], mode: str = 'r', encoding: str = 'utf-8', **kwargs):
    """Safely open a file, handling Windows long paths.

    Creates parent directories automatically for write/append modes.
    Returns a regular file handle — use in ``with`` statements.
    """
    file_path = _ensure_path(file_path)
    if any(c in mode for c in 'wa'):
        safe_mkdir(file_path.parent, parents=True, exist_ok=True)
    return open(fix_long_path(file_path), mode, encoding=encoding, **kwargs)


def safe_exists(file_path: Union[str, Path]) -> bool:
    """Safely check if a file exists, handling Windows long paths."""
    return fix_long_path(file_path).exists()
