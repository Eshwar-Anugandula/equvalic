"""
Artifacts directory normalization utilities.

Handles cases where ZIP extraction or folder upload creates
nested directory structures that need to be flattened to find
the actual artifacts root.
"""

import tempfile
import zipfile
from pathlib import Path


def extract_artifacts_from_zip(zip_path: Path) -> Path:
    """
    Extract a ZIP archive of analysis artifacts to a temp directory
    and return the normalized artifacts root.

    Raises ValueError if the file is not a valid ZIP archive.
    """
    zip_path = Path(zip_path)
    if not zipfile.is_zipfile(zip_path):
        raise ValueError(f"Not a valid ZIP archive: {zip_path}")

    extract_dir = Path(tempfile.mkdtemp(prefix="artifacts_"))
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(extract_dir)

    return normalize_artifacts_root(extract_dir)


def normalize_artifacts_root(artifacts_path: Path) -> Path:
    """
    Walk into single-child directories to find the real artifacts root.

    When a ZIP is extracted, it often creates a wrapper directory like:
        extracted/my_project/unified/enriched_manifest.json
    This function detects that pattern and returns the inner directory
    so the conversion engine sees the artifacts directly.
    """
    p = Path(artifacts_path)

    # Walk into single-child directories (max 3 levels to avoid infinite loops)
    for _ in range(3):
        children = [c for c in p.iterdir() if not c.name.startswith('.')]
        if len(children) == 1 and children[0].is_dir():
            p = children[0]
        else:
            break

    return p
