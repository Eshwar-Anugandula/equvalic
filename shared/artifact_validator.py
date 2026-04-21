"""Artifact validation against JSON Schema definitions.

Validates analysis/conversion artifacts (wave plans, enriched manifests,
IR files, etc.) against their corresponding JSON Schema Draft-07 definitions.
Also provides source file checks and atomic copy operations.

Requirements: Req 2.1–2.7, Design §3.4
"""
import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import List

import jsonschema

logger = logging.getLogger(__name__)

SCHEMA_MAP = {
    "wave_plan":              "wave_plan.schema.json",
    "enriched_manifest":      "enriched_manifest.schema.json",
    "unified_architecture":   "unified_architecture.schema.json",
    "ir":                     "ir.schema.json",
    "program_summary":        "program_summary.schema.json",
    "platform_config":        "platform_config.schema.json",
}


@dataclass
class ValidationError:
    file_path: str
    schema_type: str
    message: str
    json_path: str


class ArtifactValidator:
    def __init__(self, schemas_dir: Path):
        self._schemas_dir = schemas_dir
        self._schema_cache: dict = {}

    def _load_schema(self, schema_type: str) -> dict:
        if schema_type not in self._schema_cache:
            schema_file = self._schemas_dir / SCHEMA_MAP[schema_type]
            with open(schema_file) as f:
                self._schema_cache[schema_type] = json.load(f)
        return self._schema_cache[schema_type]

    def validate(self, artifact: dict, schema_type: str, file_path: str = "") -> List[ValidationError]:
        schema = self._load_schema(schema_type)
        errors = []
        validator = jsonschema.Draft7Validator(schema)
        for err in validator.iter_errors(artifact):
            errors.append(ValidationError(
                file_path=file_path,
                schema_type=schema_type,
                message=err.message,
                json_path="$." + ".".join(str(p) for p in err.absolute_path),
            ))
        return errors

    def _inject_project_id_if_missing(self, artifact: dict, artifacts_dir: Path) -> dict:
        """Inject project_id if missing (analysis engine may not produce it)."""
        if "project_id" not in artifact:
            project_id = artifacts_dir.parent.name or "unknown"
            artifact = dict(artifact)  # Don't mutate original
            artifact["project_id"] = project_id
            logger.warning(f"unified_architecture.json missing project_id, defaulting to '{project_id}'")
        return artifact

    def validate_file(self, file_path: Path, schema_type: str, artifacts_dir: Path = None) -> List[ValidationError]:
        with open(file_path) as f:
            artifact = json.load(f)
        # Inject project_id for unified_architecture if missing
        if schema_type == "unified_architecture" and artifacts_dir:
            artifact = self._inject_project_id_if_missing(artifact, artifacts_dir)
        return self.validate(artifact, schema_type, str(file_path))

    def validate_project_artifacts(self, artifacts_dir: Path) -> List[ValidationError]:
        """Validates all artifacts for a project. Also checks source file presence."""
        all_errors = []
        unified_dir = artifacts_dir / "unified"

        # Validate top-level artifacts
        for fname, schema_type in [
            ("enriched_manifest.json",    "enriched_manifest"),
            ("unified_architecture.json", "unified_architecture"),
            ("wave_plan.json",            "wave_plan"),
        ]:
            fpath = unified_dir / fname if fname != "wave_plan.json" else artifacts_dir / fname
            if fpath.exists():
                all_errors.extend(self.validate_file(fpath, schema_type, artifacts_dir))
            else:
                all_errors.append(ValidationError(
                    file_path=str(fpath), schema_type=schema_type,
                    message=f"Required artifact missing: {fname}", json_path="$"
                ))

        # Validate per-program artifacts + source file check
        analysis_dir = artifacts_dir / "analysis"
        if analysis_dir.exists():
            for batch_dir in analysis_dir.iterdir():
                if batch_dir.is_dir() and batch_dir.name.startswith("batch_"):
                    # IR validation
                    ir_path = batch_dir / "ir" / "IR.json"
                    if ir_path.exists():
                        all_errors.extend(self.validate_file(ir_path, "ir"))
                    # Source file check (F-05)
                    if not self.check_source_files(batch_dir):
                        logger.warning(f"No COBOL source file in {batch_dir}/source/")

        return all_errors

    def check_source_files(self, program_dir: Path) -> bool:
        source_dir = program_dir / "source"
        if not source_dir.exists():
            return False
        return any(
            f.suffix.lower() in (".cbl", ".cob", ".cobol")
            for f in source_dir.iterdir() if f.is_file()
        )

    def copy_source_atomic(self, source_file: Path, program_dir: Path) -> None:
        """Atomic copy: write to .tmp/, then rename to source/. [F-05]"""
        source_dir = program_dir / "source"
        tmp_dir = program_dir / "source" / ".tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_dest = tmp_dir / source_file.name
        try:
            shutil.copy2(source_file, tmp_dest)
            source_dir.mkdir(parents=True, exist_ok=True)
            final_dest = source_dir / source_file.name
            tmp_dest.rename(final_dest)
        except Exception as e:
            # Cleanup on failure
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)
            raise RuntimeError(f"SOURCE_COPY_FAILED: {source_file} → {program_dir}: {e}")
