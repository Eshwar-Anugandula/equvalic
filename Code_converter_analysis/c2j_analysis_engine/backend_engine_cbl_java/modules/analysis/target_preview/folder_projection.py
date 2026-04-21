import sys
from pathlib import Path


def _ensure_workspace_on_path() -> None:
    """Allow ``import shared.layout_contract`` when workspace root is not on PYTHONPATH."""
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "shared" / "layout_contract.py").is_file():
            root = str(parent)
            if root not in sys.path:
                sys.path.insert(0, root)
            return
    raise RuntimeError(
        "Could not find workspace shared/layout_contract.py — run the analysis engine "
        "inside the platform repository checkout (parent folders must contain shared/)."
    )


_ensure_workspace_on_path()

from shared.layout_contract import (  # noqa: E402
    LAYOUT_CONTRACT_VERSION,
    project_folder_structure,
)

__all__ = ["project_folder_structure", "LAYOUT_CONTRACT_VERSION"]
