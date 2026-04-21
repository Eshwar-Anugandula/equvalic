"""
Manifest loader with schema validation
Loads and validates input artifacts from Analysis Engine
"""

import json
import logging
from pathlib import Path

try:
    from .ir_deduplication_service import IRDeduplicationService
except ImportError:
    from core.ir_deduplication_service import IRDeduplicationService
from shared.artifact_validator import ArtifactValidator
from shared.platform_config import PlatformConfig
from ir_schema.version import MIN_SUPPORTED_VERSION
from ir_schema.validators import validate_ir, IRVersionError


class ManifestLoader:
    """Loads and validates input artifacts"""
    
    def __init__(self, artifacts_dir: str):
        """
        Initialize loader
        
        Args:
            artifacts_dir: Directory containing analysis artifacts
        """
        self.artifacts_dir = Path(artifacts_dir)
        self.logger = logging.getLogger(__name__)
        self.ir_deduplicator = IRDeduplicationService()
        _cfg = PlatformConfig.load()
        _default_schemas = Path(_cfg.get("schemas_dir", "shared/schemas"))
        # If the configured path is relative and doesn't exist, resolve from
        # the workspace root (4 levels up from this file) where shared/ lives.
        if not _default_schemas.is_absolute() and not _default_schemas.exists():
            _ws_root = Path(__file__).parent.parent.parent.parent
            _default_schemas = _ws_root / _default_schemas
        self._validator = ArtifactValidator(_default_schemas)

    def _load_and_validate(self, file_path: Path, schema_type: str) -> dict:
        """Load a JSON artifact and validate against its schema.

        Args:
            file_path: Path to the JSON artifact file.
            schema_type: Schema type key (e.g. 'enriched_manifest', 'ir').

        Returns:
            Parsed dict from the JSON file.

        Raises:
            ValueError: If schema validation fails.
        """
        with open(file_path) as f:
            data = json.load(f)
        errors = self._validator.validate(data, schema_type, str(file_path))
        if errors:
            raise ValueError(
                f"Artifact validation failed for {file_path}: "
                + "; ".join(f"{e.json_path}: {e.message}" for e in errors)
            )
        return data

    def load_consolidation_rules(self) -> dict:
        """Load optional Stage 6.8 ``consolidation_rules.json`` (cross-program emergent patterns)."""
        path = self.artifacts_dir / "unified" / "consolidation_rules.json"
        if not path.exists():
            matches = list(self.artifacts_dir.glob("**/consolidation_rules.json"))
            if matches:
                path = matches[0]
                self.logger.info(f"Found consolidation_rules.json via search: {path}")
            else:
                return {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception as e:
            self.logger.warning("Could not load consolidation_rules.json: %s", e)
            return {}

    def load_shared_util_candidates(self) -> dict:
        """Load optional Stage 6.9 ``shared_util_candidates.json`` (duplicate logic clusters)."""
        path = self.artifacts_dir / "unified" / "shared_util_candidates.json"
        if not path.exists():
            matches = list(self.artifacts_dir.glob("**/shared_util_candidates.json"))
            if matches:
                path = matches[0]
                self.logger.info(f"Found shared_util_candidates.json via search: {path}")
            else:
                return {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception as e:
            self.logger.warning("Could not load shared_util_candidates.json: %s", e)
            return {}

    
    def load_enriched_manifest(self) -> dict:
        """Load and validate enriched_manifest.json"""
        # Try unified directory first
        path = self.artifacts_dir / "unified" / "enriched_manifest.json"
        if not path.exists():
            # Fallback to root
            path = self.artifacts_dir / "enriched_manifest.json"
        if not path.exists():
            # Recursive search fallback
            matches = list(self.artifacts_dir.glob("**/enriched_manifest.json"))
            if matches:
                path = matches[0]
                self.logger.info(f"Found enriched_manifest.json via recursive search: {path}")
            else:
                # List what IS in the directory to help debug
                contents = list(self.artifacts_dir.iterdir()) if self.artifacts_dir.exists() else []
                content_names = [c.name for c in contents[:20]]
                raise FileNotFoundError(
                    f"enriched_manifest.json not found in {self.artifacts_dir}. "
                    f"Searched: unified/, root, and recursive glob. "
                    f"Directory contains: {content_names}"
                )
        
        data = self._load_and_validate(path, "enriched_manifest")
        gen_path = path.parent / "generation_manifest.json"
        if gen_path.exists():
            self.logger.warning(
                "generation_manifest.json is present next to enriched_manifest.json; "
                "the conversion engine uses enriched_manifest.json only as the canonical class blueprint."
            )
        return data

    def load_unified_architecture(self) -> dict:
        """Load and validate unified_architecture.json"""
        # Try unified directory first
        path = self.artifacts_dir / "unified" / "unified_architecture.json"
        if not path.exists():
            # Fallback to root
            path = self.artifacts_dir / "unified_architecture.json"
        if not path.exists():
            # Recursive search fallback
            matches = list(self.artifacts_dir.glob("**/unified_architecture.json"))
            if matches:
                path = matches[0]
                self.logger.info(f"Found unified_architecture.json via recursive search: {path}")
            else:
                contents = list(self.artifacts_dir.iterdir()) if self.artifacts_dir.exists() else []
                content_names = [c.name for c in contents[:20]]
                raise FileNotFoundError(
                    f"unified_architecture.json not found in {self.artifacts_dir}. "
                    f"Directory contains: {content_names}"
                )

        # Inject project_id if missing (analysis engine may not produce it)
        with open(path) as f:
            data = json.load(f)
        if "project_id" not in data:
            data["project_id"] = self.artifacts_dir.parent.name or "unknown"
            self.logger.warning(
                f"unified_architecture.json missing project_id, defaulting to '{data['project_id']}'"
            )
        errors = self._validator.validate(data, "unified_architecture", str(path))
        if errors:
            raise ValueError(
                f"Artifact validation failed for {path}: "
                + "; ".join(f"{e.json_path}: {e.message}" for e in errors)
            )
        return data

    
    def load_project_dependency_graph(self) -> dict:
        """Load and validate project_dependency_graph.json"""
        # Try analysis directory first
        path = self.artifacts_dir / "analysis" / "project_dependency_graph.json"
        if not path.exists():
            # Fallback to root
            path = self.artifacts_dir / "project_dependency_graph.json"
        
        if not path.exists():
            print("⚠️  Warning: project_dependency_graph.json not found")
            return {}
        
        artifact = self._load_json(path)
        errors = self._validator.validate(artifact, 'project_dependency_graph', str(path))
        if errors:
            self.logger.warning(f"project_dependency_graph validation errors: {errors}")
        return artifact
    
    def load_ir_files(self) -> dict:
        """
        Load all IR.json files (one per program)
        
        Returns:
            Dict mapping program_name -> IR data.
            Programs whose IR fails schema validation are marked FAILED
            (logged) and excluded from the result.
        """
        ir_files = {}
        
        # Try to find IR files in batch directories
        analysis_dir = self.artifacts_dir / "analysis"
        if analysis_dir.exists():
            # Check if there's a nested analysis/analysis structure
            nested_analysis = analysis_dir / "analysis"
            search_dir = nested_analysis if nested_analysis.exists() else analysis_dir
            
            for batch_dir in search_dir.glob("batch_*"):
                ir_dir = batch_dir / "ir"
                if ir_dir.exists():
                    ir_file = ir_dir / "IR.json"
                    if ir_file.exists():
                        program_name = batch_dir.name.replace('batch_', '')
                        try:
                            artifact = self._load_and_validate(ir_file, "ir")
                            artifact = self._deduplicate_ir_data(artifact, ir_file)
                            self._validate_ir_version(artifact)
                            ir_files[program_name] = artifact
                        except (ValueError, IRVersionError) as e:
                            self.logger.error(
                                f"Program {program_name} FAILED: {e}"
                            )
                            continue
                        # Check for COBOL source files in the program directory
                        if not self._validator.check_source_files(batch_dir):
                            self.logger.warning(
                                f"No COBOL source file found in {batch_dir}/source/ "
                                f"for program {program_name}"
                            )
        
        # Fallback: try ir directory at root
        if not ir_files:
            ir_dir = self.artifacts_dir / "ir"
            if ir_dir.exists():
                for ir_file in ir_dir.glob("*.json"):
                    program_name = ir_file.stem
                    try:
                        artifact = self._load_and_validate(ir_file, "ir")
                        artifact = self._deduplicate_ir_data(artifact, ir_file)
                        self._validate_ir_version(artifact)
                        ir_files[program_name] = artifact
                    except (ValueError, IRVersionError) as e:
                        self.logger.error(
                            f"Program {program_name} FAILED: {e}"
                        )
                        continue
        
        return ir_files

    def load_ast_files(self, ir_keys: set[str] | None = None) -> dict[str, dict]:
        """
        Load all AST JSON files (one per program).

        Args:
            ir_keys: Optional set of program keys from load_ir_files().
                     When provided, logs a warning for any AST file whose
                     derived key does not appear in ir_keys (orphan detection).

        Returns:
            Dict mapping program_name -> parsed AST data.
            Programs with invalid JSON are logged and excluded.
        """
        ast_files: dict[str, dict] = {}

        # Try to find AST files in batch_* and online_* directories
        analysis_dir = self.artifacts_dir / "analysis"
        if analysis_dir.exists():
            # Check if there's a nested analysis/analysis structure
            nested_analysis = analysis_dir / "analysis"
            search_dir = nested_analysis if nested_analysis.exists() else analysis_dir
            
            for pattern in ("batch_*", "online_*"):
                for prog_dir in search_dir.glob(pattern):
                    ast_dir = prog_dir / "ast"
                    if not ast_dir.exists():
                        continue
                    for ast_file in ast_dir.glob("*_ast.json"):
                        # Derive program key by stripping prefix
                        dir_name = prog_dir.name
                        if dir_name.startswith("batch_"):
                            program_name = dir_name[len("batch_"):]
                        elif dir_name.startswith("online_"):
                            program_name = dir_name[len("online_"):]
                        else:
                            program_name = dir_name
                        try:
                            with open(ast_file, "r") as f:
                                ast_files[program_name] = json.load(f)
                        except json.JSONDecodeError:
                            self.logger.error(
                                f"Invalid JSON in AST file for program "
                                f"{program_name}: {ast_file}"
                            )
                            continue

        # Fallback: try ast/ directory at artifacts root
        if not ast_files:
            fallback_dir = self.artifacts_dir / "ast"
            if fallback_dir.exists():
                for ast_file in fallback_dir.glob("*.json"):
                    program_name = ast_file.stem
                    try:
                        with open(ast_file, "r") as f:
                            ast_files[program_name] = json.load(f)
                    except json.JSONDecodeError:
                        self.logger.error(
                            f"Invalid JSON in AST file for program "
                            f"{program_name}: {ast_file}"
                        )
                        continue

        # No AST files found anywhere
        if not ast_files:
            self.logger.warning("No AST files found in analysis output")
            return {}

        # Orphan detection: AST keys not present in IR keys
        if ir_keys is not None:
            for key in ast_files:
                if key not in ir_keys:
                    self.logger.warning(
                        f"Orphaned AST file: program '{key}' has AST data "
                        f"but no corresponding IR file"
                    )

        return ast_files

    def load_program_summaries(self) -> dict:
        """
        Load all program_summary.json files
        
        Returns:
            Dict mapping program_name -> summary data
        """
        summaries = {}
        
        # Try to find summaries in batch directories
        analysis_dir = self.artifacts_dir / "analysis"
        if analysis_dir.exists():
            # Check if there's a nested analysis/analysis structure
            nested_analysis = analysis_dir / "analysis"
            search_dir = nested_analysis if nested_analysis.exists() else analysis_dir
            
            for batch_dir in search_dir.glob("batch_*"):
                summary_dir = batch_dir / "summary"
                if summary_dir.exists():
                    for summary_file in summary_dir.glob("*_program_summary.json"):
                        program_name = batch_dir.name.replace('batch_', '')
                        artifact = self._load_json(summary_file)
                        errors = self._validator.validate(artifact, 'program_summary', str(summary_file))
                        if errors:
                            self.logger.warning(f"program_summary validation errors for {program_name}: {errors}")
                        summaries[program_name] = artifact
        
        # Fallback: try summaries directory at root
        if not summaries:
            summary_dir = self.artifacts_dir / "summaries"
            if summary_dir.exists():
                for summary_file in summary_dir.glob("*_summary.json"):
                    program_name = summary_file.stem.replace('_summary', '')
                    artifact = self._load_json(summary_file)
                    errors = self._validator.validate(artifact, 'program_summary', str(summary_file))
                    if errors:
                        self.logger.warning(f"program_summary validation errors for {program_name}: {errors}")
                    summaries[program_name] = artifact
        
        return summaries
    
    def _load_json(self, path: Path) -> dict:
        """Load JSON file"""
        if not path.exists():
            raise FileNotFoundError(f"Artifact not found: {path}")
        
        with open(path, 'r') as f:
            return json.load(f)

    def _load_json_optional(self, path: Path) -> dict:
        """Load JSON file if it exists; return empty dict otherwise."""
        if not path.exists():
            return {}
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            self.logger.warning(f"Could not load {path}: {e}")
            return {}

    def load_cics_resources(self) -> dict:
        """Load unified/cics_resources.json (optional). Returns {} if missing."""
        path = self.artifacts_dir / "unified" / "cics_resources.json"
        data = self._load_json_optional(path)
        if data:
            self.logger.info("Loaded cics_resources.json")
        return data

    def load_bms_maps(self) -> dict:
        """Load unified/bms_maps.json (optional). Returns {} if missing."""
        path = self.artifacts_dir / "unified" / "bms_maps.json"
        data = self._load_json_optional(path)
        if data:
            self.logger.info("Loaded bms_maps.json")
        return data

    def load_batch_schedule(self) -> dict:
        """Load unified/batch_schedule.json (optional). Returns {} if missing."""
        path = self.artifacts_dir / "unified" / "batch_schedule.json"
        data = self._load_json_optional(path)
        if data:
            self.logger.info("Loaded batch_schedule.json")
        return data

    def load_db2_ddl(self) -> dict:
        """Load unified/db2_ddl.json (optional). Returns {} if missing."""
        path = self.artifacts_dir / "unified" / "db2_ddl.json"
        data = self._load_json_optional(path)
        if data:
            self.logger.info("Loaded db2_ddl.json")
        return data

    def load_classification_report(self) -> dict:
        """Load classification_report.json (optional). Returns {} if missing."""
        for base in (self.artifacts_dir / "unified", self.artifacts_dir):
            path = base / "classification_report.json"
            if path.exists():
                data = self._load_json_optional(path)
                if data:
                    self.logger.info("Loaded classification_report.json")
                return data
        return {}

    def load_project_dna(self) -> dict:
        """Load project_dna.json (optional). Returns {} if missing."""
        path = self.artifacts_dir / "project_dna.json"
        data = self._load_json_optional(path)
        if data:
            self.logger.info("Loaded project_dna.json")
        return data

    def load_jcl_metadata(self) -> dict:
        """
        Load per-program jcl_metadata.json from analysis/batch_<name>/jcl_metadata.json.
        Returns dict mapping program_name -> jcl_metadata.
        """
        result = {}
        analysis_dir = self.artifacts_dir / "analysis"
        if not analysis_dir.exists():
            return result
        
        # Check if there's a nested analysis/analysis structure
        nested_analysis = analysis_dir / "analysis"
        search_dir = nested_analysis if nested_analysis.exists() else analysis_dir
        
        for batch_dir in search_dir.glob("batch_*"):
            program_name = batch_dir.name.replace("batch_", "")
            path = batch_dir / "jcl_metadata.json"
            data = self._load_json_optional(path)
            if data:
                result[program_name] = data
        if result:
            self.logger.info(f"Loaded jcl_metadata for {len(result)} program(s)")
        return result

    def _validate_ir_version(self, ir_dict: dict) -> None:
        """Check IR schema version and run structural validation.

        Args:
            ir_dict: The loaded IR dictionary.

        Raises:
            IRVersionError: If the version is below MIN_SUPPORTED_VERSION.
            ValueError: If validate_ir() finds structural problems.
        """
        version = ir_dict.get('ir_schema_version', '0.0')
        if tuple(map(int, version.split('.'))) < tuple(map(int, MIN_SUPPORTED_VERSION.split('.'))):
            raise IRVersionError(
                f"IR schema version {version} is below minimum supported version "
                f"{MIN_SUPPORTED_VERSION}. Re-run the analysis engine to produce "
                f"compatible IR."
            )
        validate_ir(ir_dict)

    def _deduplicate_ir_data(self, ir_data: dict, source: Path) -> dict:
        """Run IR deduplication with logging safety."""
        try:
            return self.ir_deduplicator.deduplicate_ir_data(
                ir_data,
                source=str(source)
            )
        except Exception as exc:
            self.logger.warning(f"IR deduplication failed for {source}: {exc}")
            return ir_data
