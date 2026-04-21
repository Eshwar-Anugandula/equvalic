"""
Git ingestion helper for pulling a public GitHub repo/branch and preparing COBOL sources.

Notes:
- Public repo only (per current requirements). Authentication can be added later.
- Uses shallow clone to reduce bandwidth/time.
- Places files under a directory named after the repo/project.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple


class GitIngestor:
    """Utility to clone/pull a public Git repo/branch into a workspace."""

    def __init__(self, workspace_root: Path):
        self.workspace_root = Path(workspace_root)
        self.workspace_root.mkdir(parents=True, exist_ok=True)

    def clone_repo(
        self,
        repo_url: str,
        branch: str,
        project_name: Optional[str] = None,
        subdir: Optional[str] = None,
    ) -> Tuple[Path, Path]:
        """
        Clone the repo/branch into a workspace folder named after the project.

        Args:
            repo_url: Git repository URL (public).
            branch: Branch name to checkout.
            project_name: Optional explicit project folder name; defaults to repo basename.
            subdir: Optional subdirectory inside the repo to use as working dir.

        Returns:
            (repo_root_path, workdir_path)
        """
        project = project_name or self._derive_project_name(repo_url)
        repo_root = self.workspace_root / project

        # Clean existing directory to ensure fresh clone
        if repo_root.exists():
            shutil.rmtree(repo_root)

        # Shallow clone
        cmd = [
            "git",
            "clone",
            "--depth",
            "1",
            "--branch",
            branch,
            repo_url,
            str(repo_root),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"Git clone failed: {result.stderr.strip() or result.stdout.strip()}"
            )

        workdir = repo_root / subdir if subdir else repo_root
        if not workdir.exists():
            raise FileNotFoundError(f"Requested subdir does not exist: {workdir}")

        return repo_root, workdir

    @staticmethod
    def _derive_project_name(repo_url: str) -> str:
        name = repo_url.rstrip("/").split("/")[-1]
        if name.endswith(".git"):
            name = name[:-4]
        return name or "repo"


