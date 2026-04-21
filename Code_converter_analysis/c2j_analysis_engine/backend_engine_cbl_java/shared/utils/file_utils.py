"""
Shared File Utilities

Common file operations used across modules.
"""
import json
import shutil
from pathlib import Path
from typing import Dict, Any, Optional, List
from utils.system_logging import SystemLogger

logger = SystemLogger("shared.utils.file_utils")


def ensure_directory(path: Path) -> Path:
    """
    Ensure a directory exists, creating it if necessary.
    
    Args:
        path: Directory path
        
    Returns:
        Path object (normalized)
    """
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_json(data: Dict[str, Any], file_path: Path, indent: int = 2) -> bool:
    """
    Save data to JSON file.
    
    Args:
        data: Data to save
        file_path: Path to JSON file
        indent: JSON indentation
        
    Returns:
        True if successful, False otherwise
    """
    try:
        ensure_directory(file_path.parent)
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=indent, ensure_ascii=False)
        return True
    except Exception as e:
        logger.error(f"Failed to save JSON to {file_path}: {e}", exc_info=True)
        return False


def load_json(file_path: Path) -> Optional[Dict[str, Any]]:
    """
    Load data from JSON file.
    
    Args:
        file_path: Path to JSON file
        
    Returns:
        Loaded data or None if failed
    """
    try:
        if not file_path.exists():
            return None
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load JSON from {file_path}: {e}", exc_info=True)
        return None


def copy_file(source: Path, destination: Path) -> bool:
    """
    Copy a file from source to destination.
    
    Args:
        source: Source file path
        destination: Destination file path
        
    Returns:
        True if successful, False otherwise
    """
    try:
        ensure_directory(destination.parent)
        shutil.copy2(source, destination)
        return True
    except Exception as e:
        logger.error(f"Failed to copy {source} to {destination}: {e}", exc_info=True)
        return False


def get_file_size(file_path: Path) -> Optional[int]:
    """
    Get file size in bytes.
    
    Args:
        file_path: Path to file
        
    Returns:
        File size in bytes or None if file doesn't exist
    """
    try:
        if file_path.exists():
            return file_path.stat().st_size
        return None
    except Exception as e:
        logger.error(f"Failed to get file size for {file_path}: {e}", exc_info=True)
        return None


def find_files(directory: Path, pattern: str = "*.json", recursive: bool = True) -> List[Path]:
    """
    Find files matching a pattern.
    
    Args:
        directory: Directory to search
        pattern: File pattern (e.g., "*.json", "*.java")
        recursive: Whether to search recursively
        
    Returns:
        List of matching file paths
    """
    try:
        if recursive:
            return list(directory.rglob(pattern))
        else:
            return list(directory.glob(pattern))
    except Exception as e:
        logger.error(f"Failed to find files in {directory}: {e}", exc_info=True)
        return []

