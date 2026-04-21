import os
from pathlib import Path


class PathResolver:
    @staticmethod
    def resolve_artifacts_dir(project_dir: Path) -> Path:
        return PathResolver.normalize(project_dir / "analysis")

    @staticmethod
    def resolve_wave_plan_path(project_dir: Path) -> Path:
        return PathResolver.normalize(project_dir / "analysis" / "wave_plan.json")

    @staticmethod
    def resolve_program_dir(artifacts_dir: Path, program_name: str) -> Path:
        # Matches existing layout: analysis/analysis/batch_{PROGRAM_NAME}/
        return PathResolver.normalize(artifacts_dir / "analysis" / f"batch_{program_name}")

    @staticmethod
    def resolve_unified_dir(artifacts_dir: Path) -> Path:
        return PathResolver.normalize(artifacts_dir / "unified")

    @staticmethod
    def normalize(path: Path) -> Path:
        return Path(os.path.normpath(str(path).replace("\\", os.sep).replace("/", os.sep))).resolve()

    @staticmethod
    def validate_exists(path: Path) -> None:
        if not path.exists():
            raise FileNotFoundError(
                f"Expected artifact path does not exist: {path}\n"
                f"Expected structure: analysis/batch_{{PROGRAM}}/ir/IR.json"
            )
