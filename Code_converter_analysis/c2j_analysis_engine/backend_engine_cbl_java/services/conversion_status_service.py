"""
Conversion Status Service

Provides simple conversion status for dashboard:
- Input file counts (COBOL, copybooks, JCL)
- Output counts (success, partial, failed)
- File-level status with stage tracking
"""
from pathlib import Path
from typing import Dict, List, Any
import json
from utils.system_logging import SystemLogger

logger = SystemLogger("services.conversion_status")


class ConversionStatusService:
    """Service for generating conversion status for dashboard"""
    
    def __init__(self):
        self.logger = logger
    
    def get_conversion_status(self, project_id: str, project_dir: Path, save_to_disk: bool = True) -> Dict[str, Any]:
        """
        Get conversion status for a project.
        
        Args:
            project_id: Project identifier
            project_dir: Project directory path (from projects_db)
            save_to_disk: Whether to save the status to disk (default: True)
            
        Returns:
            Dictionary with input counts, output counts, and file status
        """
        try:
            if not project_dir.exists():
                return {
                    "success": False,
                    "error": f"Project directory not found: {project_dir}"
                }
            
            # Check if cached status exists and is recent (< 5 minutes old)
            cached_status = self._load_cached_status(project_dir)
            if cached_status:
                self.logger.info(f"Using cached conversion status for {project_id}")
                return cached_status
            
            # Count input files
            input_counts = self._count_input_files(project_dir)
            
            # Count output artifacts
            output_counts = self._count_output_artifacts(project_dir)
            
            # Get file-level status
            files = self._get_file_status_list(project_dir)
            
            # Build status response
            from datetime import datetime
            status = {
                "success": True,
                "project_id": project_id,
                "generated_at": datetime.now().isoformat(),
                "input_counts": input_counts,
                "output_counts": output_counts,
                "files": files
            }
            
            # Save to disk if requested
            if save_to_disk:
                self._save_status_to_disk(project_dir, status)
            
            # Re-apply conversion enrichment if conversion data exists
            pointer_file = project_dir / "analysis" / "conversion_output_pointer.json"
            if pointer_file.is_file():
                try:
                    pointer_data = json.loads(pointer_file.read_text(encoding="utf-8"))
                    output_dir = Path(pointer_data.get("output_dir", ""))
                    if output_dir.is_dir():
                        status = self.enrich_with_conversion_health_card(project_dir, output_dir)
                        self.logger.info(f"Re-enriched status after cache expiry for {project_id}")
                except Exception as e:
                    self.logger.warning(f"Could not re-enrich after cache expiry: {e}")
            
            return status
            
        except Exception as e:
            self.logger.error(f"Error getting conversion status: {e}")
            return {
                "success": False,
                "error": str(e)
            }
    
    def _save_status_to_disk(self, project_dir: Path, status: Dict[str, Any]) -> None:
        """Save conversion status to disk for caching"""
        try:
            # Save to analysis directory
            analysis_dir = project_dir / "analysis"
            if not analysis_dir.exists():
                analysis_dir.mkdir(parents=True, exist_ok=True)
            
            status_file = analysis_dir / "conversion_status.json"
            with open(status_file, 'w') as f:
                json.dump(status, f, indent=2)
            
            self.logger.info(f"Saved conversion status to {status_file}")
        except Exception as e:
            self.logger.warning(f"Could not save conversion status to disk: {e}")
    
    def _load_cached_status(self, project_dir: Path) -> Dict[str, Any]:
        """Load cached conversion status if available and recent"""
        try:
            status_file = project_dir / "analysis" / "conversion_status.json"
            
            if not status_file.exists():
                return None
            
            # Check if file is recent (< 5 minutes old)
            from datetime import datetime, timedelta
            file_age = datetime.now() - datetime.fromtimestamp(status_file.stat().st_mtime)
            if file_age > timedelta(minutes=5):
                self.logger.debug(f"Cached status is too old ({file_age}), regenerating")
                return None
            
            # Load and return cached status
            with open(status_file) as f:
                cached = json.load(f)
            
            # Verify it has required fields
            if all(k in cached for k in ["success", "input_counts", "output_counts", "files"]):
                return cached
            
            return None
            
        except Exception as e:
            self.logger.debug(f"Could not load cached status: {e}")
            return None
    
    def _count_input_files(self, project_dir: Path) -> Dict[str, int]:
        """Count uploaded files from sources/ for reconciliation with conversion status and file list."""
        analysis_dir = project_dir / "analysis" / "analysis"
        uploaded = self._get_uploaded_files_from_sources(project_dir)
        cobol_count = sum(1 for u in uploaded if u["type"] == "cobol")
        jcl_count = sum(1 for u in uploaded if u["type"] == "jcl")
        copybook_count = sum(1 for u in uploaded if u["type"] == "copybook")
        total = cobol_count + jcl_count + copybook_count

        cobol_batch = 0
        cobol_cics = 0
        if analysis_dir.exists():
            cics_count = self._count_cics_programs(project_dir)
            cobol_in_conv = sum(1 for d in analysis_dir.glob("batch_*") if not self._has_jcl_metadata(d))
            cobol_batch = cobol_in_conv - cics_count
            cobol_cics = cics_count

        return {
            "cobol": cobol_count,
            "cobol_batch": cobol_batch,
            "cobol_cics": cobol_cics,
            "copybooks": copybook_count,
            "jcl": jcl_count,
            "total": total
        }
    
    def _count_cics_programs(self, project_dir: Path) -> int:
        """Count CICS programs from IR files"""
        analysis_dir = project_dir / "analysis" / "analysis"
        if not analysis_dir.exists():
            return 0
        
        cics_count = 0
        for prog_dir in analysis_dir.glob("batch_*"):
            ir_file = prog_dir / "ir" / "IR.json"
            if ir_file.exists():
                try:
                    with open(ir_file) as f:
                        ir_data = json.load(f)
                    
                    if ir_data.get('uses_cics') or ir_data.get('program_type') == 'CICS_ONLINE':
                        cics_count += 1
                except Exception:
                    pass
        
        return cics_count
    
    def _count_output_artifacts(self, project_dir: Path) -> Dict[str, int]:
        """Count output artifacts by status with detailed breakdown"""
        analysis_dir = project_dir / "analysis" / "analysis"
        
        # Copybook count from sources (they don't get batch_*; used as dependencies)
        copybook_count = 0
        sources_dir = project_dir / "sources"
        if sources_dir.exists():
            copybook_count = len(list(sources_dir.glob("**/*.cpy")) + list(sources_dir.glob("**/*.ccp")))

        if not analysis_dir.exists():
            # No conversion output: all uploaded COBOL/JCL count as failed for reconciliation
            uploaded = self._get_uploaded_files_from_sources(project_dir)
            failed = sum(1 for u in uploaded if u["type"] in ("cobol", "jcl"))
            cobol_fail = sum(1 for u in uploaded if u["type"] == "cobol")
            jcl_fail = sum(1 for u in uploaded if u["type"] == "jcl")
            return {
                "successful": 0,
                "partial": 0,
                "failed": failed,
                "total": failed,
                "breakdown": {
                    "cobol_batch": {"successful": 0, "partial": 0, "failed": cobol_fail},
                    "cobol_cics": {"successful": 0, "partial": 0, "failed": 0},
                    "jcl": {"successful": 0, "partial": 0, "failed": jcl_fail},
                    "copybooks": {"count": copybook_count, "note": "included_as_dependencies"}
                }
            }

        # Find all program directories (batch_*)
        program_dirs = list(analysis_dir.glob("batch_*"))

        successful = 0
        partial = 0
        failed = 0
        
        breakdown = {
            "cobol_batch": {"successful": 0, "partial": 0, "failed": 0},
            "cobol_cics": {"successful": 0, "partial": 0, "failed": 0},
            "jcl": {"successful": 0, "partial": 0, "failed": 0},
            "copybooks": {"count": copybook_count, "note": "included_as_dependencies"}
        }

        for prog_dir in program_dirs:
            if self._has_jcl_metadata(prog_dir):
                successful += 1
                breakdown["jcl"]["successful"] += 1
            else:
                status = self._check_artifact_status(prog_dir)
                is_cics = self._is_cics_program(prog_dir)
                file_category = "cobol_cics" if is_cics else "cobol_batch"
                if status == "success":
                    successful += 1
                    breakdown[file_category]["successful"] += 1
                elif status == "partial":
                    partial += 1
                    breakdown[file_category]["partial"] += 1
                else:
                    failed += 1
                    breakdown[file_category]["failed"] += 1

        # Reconciliation: uploaded COBOL/JCL with no batch_* or COBOL matching a JCL-only batch_* count as failed
        uploaded = self._get_uploaded_files_from_sources(project_dir)
        for u in uploaded:
            if u["type"] == "copybook":
                continue
            prog_dir = self._find_batch_dir(analysis_dir, u["stem"])
            if u["type"] == "cobol" and prog_dir is not None and self._has_jcl_metadata(prog_dir):
                prog_dir = None  # batch_* is for JCL, not COBOL
            if prog_dir is None:
                failed += 1
                if u["type"] == "jcl":
                    breakdown["jcl"]["failed"] += 1
                else:
                    breakdown["cobol_batch"]["failed"] += 1

        total = successful + partial + failed
        return {
            "successful": successful,
            "partial": partial,
            "failed": failed,
            "total": total,
            "breakdown": breakdown
        }

    def _is_cics_program(self, prog_dir: Path) -> bool:
        """Check if a program is a CICS program"""
        try:
            ir_file = prog_dir / "ir" / "IR.json"
            if not ir_file.exists():
                return False
            
            with open(ir_file) as f:
                ir_data = json.load(f)
            
            return ir_data.get('uses_cics', False) or ir_data.get('program_type') == 'CICS_ONLINE'
        except Exception:
            return False
    
    def _check_artifact_status(self, prog_dir: Path) -> str:
        """Check if program has full/partial/failed artifacts"""
        required_dirs = ["ast", "ir", "summary", "preprocessed"]
        
        existing = []
        for d in required_dirs:
            dir_path = prog_dir / d
            if dir_path.exists() and list(dir_path.iterdir()):
                existing.append(d)
        
        if len(existing) == 4:
            return "success"
        elif len(existing) > 0:
            return "partial"
        else:
            return "failed"
    
    def _get_uploaded_files_from_sources(self, project_dir: Path) -> List[Dict[str, Any]]:
        """List all uploaded files from sources/ for reconciliation. Returns list of {name, relative_path, stem, ext, type}."""
        sources_dir = project_dir / "sources"
        if not sources_dir.exists():
            return []
        uploaded = []
        for f in sources_dir.rglob("*"):
            if not f.is_file():
                continue
            ext = (f.suffix or "").lower()
            stem = f.stem
            try:
                rel = f.relative_to(sources_dir)
                relative_path = str(rel).replace("\\", "/")
            except ValueError:
                relative_path = f.name
            name = f.name
            if ext in (".cbl", ".cob", ".cobol"):
                uploaded.append({"name": name, "relative_path": relative_path, "stem": stem, "ext": ext, "type": "cobol"})
            elif ext == ".jcl":
                uploaded.append({"name": name, "relative_path": relative_path, "stem": stem, "ext": ext, "type": "jcl"})
            elif ext in (".cpy", ".ccp"):
                uploaded.append({"name": name, "relative_path": relative_path, "stem": stem, "ext": ext, "type": "copybook"})
            # skip other extensions for conversion status list
        return sorted(uploaded, key=lambda x: (x["relative_path"].lower(), x["name"]))

    def _find_batch_dir(self, analysis_dir: Path, stem: str) -> Path:
        """Find batch_* directory for a given file stem (case-insensitive)."""
        if not analysis_dir.exists():
            return None
        stem_lower = stem.lower()
        stem_upper = stem.upper()
        for prog_dir in analysis_dir.glob("batch_*"):
            batch_stem = prog_dir.name.replace("batch_", "")
            if batch_stem.lower() == stem_lower or batch_stem == stem_upper or batch_stem == stem:
                return prog_dir
        return None

    def _get_file_status_list(self, project_dir: Path) -> List[Dict[str, Any]]:
        """
        Reconciliation: every uploaded file appears with a status (success/partial/failed/dependency).
        Failed includes files with no conversion artifacts.
        """
        sources_dir = project_dir / "sources"
        analysis_dir = project_dir / "analysis" / "analysis"
        uploaded = self._get_uploaded_files_from_sources(project_dir)
        if not uploaded:
            return []

        files = []
        for u in uploaded:
            name = u["name"]
            stem = u["stem"]
            ftype = u["type"]
            relative_path = u.get("relative_path", name)

            if ftype == "copybook":
                files.append({
                    "name": name,
                    "relative_path": relative_path,
                    "type": "copybook",
                    "status": "dependency",
                    "stages": [{"name": "Dependency", "status": "skipped"}],
                    "issue": "Included as dependency (not converted separately)"
                })
                continue

            prog_dir = self._find_batch_dir(analysis_dir, stem) if analysis_dir.exists() else None
            # For COBOL: if the only matching batch_* is JCL (same stem as a JCL file), treat as no conversion
            if ftype == "cobol" and prog_dir is not None and self._has_jcl_metadata(prog_dir):
                prog_dir = None
            if prog_dir is None:
                files.append({
                    "name": name,
                    "relative_path": relative_path,
                    "type": ftype,
                    "status": "failed",
                    "stages": [{"name": "Conversion", "status": "failed"}],
                    "issue": "No conversion artifacts (not processed or analysis failed)"
                })
                continue

            if ftype == "jcl":
                if self._has_jcl_metadata(prog_dir):
                    metadata = self._load_jcl_metadata(prog_dir)
                    files.append({
                        "name": name,
                        "relative_path": relative_path,
                        "type": "jcl",
                        "status": "metadata_extracted",
                        "stages": [
                            {"name": "Discovery", "status": "success"},
                            {"name": "Metadata Extraction", "status": "success"}
                        ],
                        "issue": None,
                        "metadata": metadata
                    })
                else:
                    files.append({
                        "name": name,
                        "relative_path": relative_path,
                        "type": "jcl",
                        "status": "failed",
                        "stages": [{"name": "Metadata Extraction", "status": "failed"}],
                        "issue": "JCL metadata not found"
                    })
                continue

            # COBOL: use same status as _count_output_artifacts so list and breakdown match
            status = self._check_artifact_status(prog_dir)
            if self._has_cobol_artifacts(prog_dir):
                stages = self._get_stage_status(prog_dir)
                issue = self._determine_issue(prog_dir, stages)
                cics_info = self._get_cics_info(prog_dir)
            else:
                stages = self._get_stage_status(prog_dir) if (prog_dir / "preprocessed").exists() else [{"name": "Conversion", "status": "failed"}]
                issue = self._determine_issue(prog_dir, stages) if stages else "Incomplete or missing artifacts"
                if not issue:
                    issue = "Incomplete or missing artifacts"
                cics_info = {}
            file_info = {
                "name": name,
                "relative_path": relative_path,
                "type": "cobol",
                "status": status,
                "stages": stages,
                "issue": issue
            }
            if cics_info:
                file_info.update(cics_info)
            files.append(file_info)

        return files
    
    def _has_cobol_artifacts(self, prog_dir: Path) -> bool:
        """Check if directory has COBOL artifacts"""
        required_dirs = ["ast", "ir", "summary"]
        return all((prog_dir / d).exists() for d in required_dirs)
    
    def _has_jcl_metadata(self, prog_dir: Path) -> bool:
        """Check if directory has JCL metadata"""
        metadata_file = prog_dir / "jcl_metadata.json"
        return metadata_file.exists()
    
    def _load_jcl_metadata(self, prog_dir: Path) -> Dict:
        """Load JCL metadata from file"""
        try:
            metadata_file = prog_dir / "jcl_metadata.json"
            with open(metadata_file) as f:
                return json.load(f)
        except Exception as e:
            self.logger.warning(f"Could not load JCL metadata: {e}")
            return {}
    
    def _get_cics_info(self, prog_dir: Path) -> Dict[str, Any]:
        """
        Extract CICS information from IR.json
        
        Returns dict with CICS metadata if program uses CICS, empty dict otherwise
        """
        try:
            ir_file = prog_dir / "ir" / "IR.json"
            if not ir_file.exists():
                return {}
            
            with open(ir_file) as f:
                ir_data = json.load(f)
            
            # Check if program uses CICS
            program_type = ir_data.get('program_type')
            uses_cics = ir_data.get('uses_cics', False)
            cics_metadata = ir_data.get('cics_metadata')
            
            if not uses_cics and not cics_metadata:
                return {}
            
            # Extract CICS information
            cics_info = {
                "is_cics": True,
                "program_type": program_type or "CICS_ONLINE",
            }
            
            if cics_metadata:
                commands = cics_metadata.get('commands', [])
                cics_info["cics_command_count"] = len(commands)
                
                # Extract command types
                command_types = list(set(cmd.get('command_type') for cmd in commands if cmd.get('command_type')))
                cics_info["cics_command_types"] = command_types
                
                # Extract programs called via LINK
                programs_called = cics_metadata.get('programs_called', [])
                if programs_called:
                    cics_info["programs_called"] = programs_called
                
                # Extract maps used
                maps_used = cics_metadata.get('maps_used', [])
                if maps_used:
                    cics_info["maps_used"] = maps_used
                
                # Check for HANDLE CONDITION
                has_handle_condition = any(
                    cmd.get('command_type') == 'HANDLE_CONDITION' 
                    for cmd in commands
                )
                if has_handle_condition:
                    cics_info["has_error_handling"] = True
                
                # Determine program role based on commands
                role = self._determine_cics_role(commands)
                if role:
                    cics_info["cics_role"] = role
            
            return cics_info
            
        except Exception as e:
            self.logger.warning(f"Could not extract CICS info: {e}")
            return {}
    
    def _determine_cics_role(self, commands: List[Dict]) -> str:
        """Determine CICS program role based on commands"""
        command_types = [cmd.get('command_type') for cmd in commands]
        
        # Has SEND/RECEIVE → Controller
        if any(ct in ['SEND', 'RECEIVE'] for ct in command_types):
            return 'Controller'
        
        # Has LINK/XCTL → Business Logic
        if any(ct in ['LINK', 'XCTL'] for ct in command_types):
            return 'Business Logic'
        
        # Has READ/WRITE → Data Access
        if any(ct in ['READ', 'WRITE', 'REWRITE', 'DELETE'] for ct in command_types):
            return 'Data Access'
        
        return 'Online Program'
    
    def _get_stage_status(self, prog_dir: Path) -> List[Dict[str, str]]:
        """Get status for each pipeline stage"""
        stages = []
        
        # Stage 1: File Discovery (always success if dir exists)
        stages.append({"name": "Discovery", "status": "success"})
        
        # Stage 2: Preprocessing
        preprocessed_dir = prog_dir / "preprocessed"
        if preprocessed_dir.exists() and list(preprocessed_dir.iterdir()):
            stages.append({"name": "Preprocess", "status": "success"})
        else:
            stages.append({"name": "Preprocess", "status": "failed"})
            return stages  # Stop here if preprocessing failed
        
        # Stage 3: Parsing
        ast_dir = prog_dir / "ast"
        if ast_dir.exists() and list(ast_dir.iterdir()):
            stages.append({"name": "Parse", "status": "success"})
        else:
            stages.append({"name": "Parse", "status": "failed"})
            return stages
        
        # Stage 4: IR Generation
        ir_dir = prog_dir / "ir"
        ir_file = ir_dir / "IR.json" if ir_dir.exists() else None
        if ir_file and ir_file.exists():
            stages.append({"name": "IR Generation", "status": "success"})
        else:
            stages.append({"name": "IR Generation", "status": "failed"})
            return stages
        
        # Stage 5: SQL Extraction (check IR for SQL metadata)
        try:
            with open(ir_file) as f:
                ir_data = json.load(f)
            sql_meta = ir_data.get("metadata", {}).get("sql_statements")
            if sql_meta is not None:
                stages.append({"name": "SQL Extraction", "status": "success"})
            else:
                stages.append({"name": "SQL Extraction", "status": "skipped"})
        except:
            stages.append({"name": "SQL Extraction", "status": "unknown"})
        
        # Stage 6: Summarization
        summary_dir = prog_dir / "summary"
        if summary_dir.exists() and list(summary_dir.iterdir()):
            stages.append({"name": "Summarization", "status": "success"})
        else:
            stages.append({"name": "Summarization", "status": "failed"})
        
        return stages
    
    def _determine_issue(self, prog_dir: Path, stages: List[Dict[str, str]]) -> str:
        """Determine the issue description based on failed stages"""
        # Check summary for skip reason (e.g., empty file)
        summary_dir = prog_dir / "summary"
        if summary_dir.exists():
            summary_files = list(summary_dir.glob("*_summary.json"))
            if summary_files:
                try:
                    import json
                    with open(summary_files[0]) as f:
                        summary = json.load(f)
                        if summary.get("status") == "skipped":
                            skip_reason = summary.get("skip_reason", "")
                            if skip_reason == "empty_file":
                                return "Empty file (placeholder)"
                except Exception:
                    pass
        
        # Check for empty file by file size
        preprocessed_dir = prog_dir / "preprocessed"
        if preprocessed_dir.exists():
            preprocessed_files = list(preprocessed_dir.glob("*.cbl"))
            if preprocessed_files:
                file_size = preprocessed_files[0].stat().st_size
                if file_size < 10:
                    return "Empty file (placeholder)"
        
        # Find first failed stage
        for stage in stages:
            if stage["status"] == "failed":
                stage_name = stage["name"]
                if stage_name == "Preprocess":
                    return "Preprocessing failed"
                elif stage_name == "Parse":
                    return "Parse error (grammar issue)"
                elif stage_name == "IR Generation":
                    return "IR generation failed"
                elif stage_name == "Summarization":
                    return "Summary generation timeout (LLM)"
        
        return None

    def _merge_compilation_errors_json_from_disk(
        self,
        report: Dict[str, Any],
        conversion_output_dir: Path,
    ) -> None:
        """Overlay per-module ``compilation_errors.json`` onto ``compilation_report``.

        Gate D writes structured errors under ``<STEM>-module/compilation_errors.json``.
        ``conversion_report.json`` sometimes still lists ``compilation_status: PASS`` or
        omits ``errors`` when the summary was produced before the final failed compile.
        Merging from disk keeps File Status and diagnostics aligned with Maven.
        """
        if not conversion_output_dir.is_dir():
            return

        roots: List[Path] = [conversion_output_dir]
        for rel in ("batch/repo", "repo"):
            p = conversion_output_dir / rel
            if p.is_dir():
                roots.append(p)

        seen_paths = set()
        any_fail = False

        def _norm_err(e: Any) -> Dict[str, Any]:
            if isinstance(e, dict):
                f = e.get("file") or e.get("java_file")
                return {
                    "file": f,
                    "java_file": f,
                    "line": e.get("line"),
                    "column": e.get("column"),
                    "message": (e.get("message") or "").strip(),
                }
            if isinstance(e, str):
                return {"file": None, "java_file": None, "line": None, "column": None, "message": e}
            return {"file": None, "java_file": None, "line": None, "column": None, "message": str(e)}

        def _err_key(er: Dict[str, Any]) -> tuple:
            return (
                er.get("file") or er.get("java_file"),
                er.get("line"),
                er.get("message"),
            )

        for root in roots:
            try:
                for ce_path in root.rglob("compilation_errors.json"):
                    try:
                        keyp = ce_path.resolve()
                    except OSError:
                        keyp = ce_path
                    if keyp in seen_paths:
                        continue
                    seen_paths.add(keyp)

                    mod_name = ce_path.parent.name
                    if not mod_name.lower().endswith("-module"):
                        continue
                    stem = mod_name[: -len("-module")].upper()
                    if not stem:
                        continue

                    try:
                        data = json.loads(ce_path.read_text(encoding="utf-8"))
                    except Exception as exc:
                        self.logger.debug("Skip %s: %s", ce_path, exc)
                        continue

                    raw_errors = data.get("errors") or []
                    total_n = int(data.get("total_errors") or 0) or len(raw_errors)
                    if total_n <= 0 and not raw_errors:
                        continue

                    normalized = [_norm_err(e) for e in raw_errors]
                    if not normalized and total_n > 0:
                        normalized = [{
                            "file": None,
                            "java_file": None,
                            "line": None,
                            "column": None,
                            "message": f"{total_n} compilation error(s) (see module compilation_errors.json)",
                        }]

                    cr = report.setdefault("compilation_report", {})
                    programs = cr.setdefault("programs", {})
                    existing = dict(programs.get(stem) or {})
                    prev_errs = existing.get("errors") or []
                    merged: List[Dict[str, Any]] = []
                    seen_k: set = set()
                    for src in (normalized, prev_errs):
                        for e in src:
                            if isinstance(e, dict):
                                ne = _norm_err(e)
                            else:
                                ne = _norm_err(str(e))
                            k = _err_key(ne)
                            if k in seen_k or not ne.get("message"):
                                continue
                            seen_k.add(k)
                            merged.append(ne)

                    existing["compilation_status"] = "FAIL"
                    existing["errors"] = merged
                    existing["compilation_errors"] = len(merged)
                    programs[stem] = existing
                    any_fail = True

            except OSError as exc:
                self.logger.debug("compilation_errors scan under %s: %s", root, exc)

        if any_fail:
            report["gate_d_maven_compile_ok"] = False

    def enrich_with_conversion_health_card(
        self,
        project_dir: Path,
        conversion_output_dir: Path,
    ) -> Dict[str, Any]:
        """Merge conversion engine health card data into conversion_status.json.

        Reads ``conversion_report.json``, ``semantic_equivalence_report.json``,
        and ``testing_report.json`` from the conversion output, builds a health
        card summary, and appends it to the existing ``conversion_status.json``
        under the ``conversion_health_card`` key.  Also enriches each file entry
        with per-program conversion gate stages.

        Returns the updated status dict.
        """
        # Load existing status
        status_file = project_dir / "analysis" / "conversion_status.json"
        status: Dict[str, Any] = {}
        if status_file.is_file():
            try:
                status = json.loads(status_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        if not status:
            status = self.get_conversion_status("", project_dir, save_to_disk=False)

        # Find conversion reports in the output tree
        report = {}
        sem_report = {}
        test_report = {}
        for candidate in [conversion_output_dir] + sorted(
            [d for d in conversion_output_dir.iterdir() if d.is_dir()], reverse=True
        )[:3] if conversion_output_dir.is_dir() else []:
            for sub in [candidate, candidate / "batch" / "repo", candidate / "repo"]:
                cr = sub / "conversion_report.json"
                if cr.is_file() and not report:
                    try:
                        report = json.loads(cr.read_text(encoding="utf-8"))
                        sr = sub / "semantic_equivalence_report.json"
                        if sr.is_file():
                            sem_report = json.loads(sr.read_text(encoding="utf-8"))
                        tr = sub / "testing_report.json"
                        if tr.is_file():
                            test_report = json.loads(tr.read_text(encoding="utf-8"))
                    except Exception:
                        pass
            if report:
                break

        if not report:
            self.logger.info("No conversion_report.json found — skipping health card enrichment")
            return status

        # Prefer on-disk Gate D artifacts when the aggregated report is stale
        self._merge_compilation_errors_json_from_disk(report, conversion_output_dir)

        # §2.10 — Load wave plan for retry history
        wave_plan_data = {}
        wave_plan_path = project_dir / "analysis" / "analysis" / "wave_plan.json"
        if not wave_plan_path.is_file():
            # Try alternate location
            wave_plan_path = project_dir / "analysis" / "wave_plan.json"
        if wave_plan_path.is_file():
            try:
                wave_plan_data = json.loads(wave_plan_path.read_text(encoding="utf-8"))
            except Exception as exc:
                self.logger.warning(f"Could not load wave plan for retry history: {exc}")

        # Build health card
        health_card = self._build_health_card_from_reports(report, sem_report, test_report)
        status["conversion_health_card"] = health_card

        # Enrich per-file entries with conversion gate stages
        outcomes = report.get("program_outcomes") or {}
        dashboard = (report.get("dashboard") or {}).get("per_program") or {}
        comp_programs = (report.get("compilation_report") or {}).get("programs") or {}
        sem_programs = {
            p.get("program_name"): p
            for p in sem_report.get("programs") or []
        }

        for file_entry in status.get("files") or []:
            name = file_entry.get("name", "")
            stem = name.rsplit(".", 1)[0].upper() if "." in name else name.upper()
            # Include programs that only appear in compilation_report (e.g. batch repo)
            if (
                stem not in outcomes
                and stem not in dashboard
                and stem not in comp_programs
            ):
                continue

            # Add conversion stages after analysis stages
            conv_stages = []

            # Diagnostics can surface late-arriving compilation errors from
            # Gate D artifacts or Maven output even when the aggregated
            # compilation summary still says PASS/UNKNOWN.
            diag = self._build_diagnostics(stem, report, sem_report, test_report, wave_plan_data)
            diag_comp_errors = (diag or {}).get("compilation_errors") or []
            healing_telemetry = (diag or {}).get("healing_telemetry") or {}

            # Gate A (code generation)
            conv_stages.append({"name": "Code Generation (Gate A)", "status": "success"})

            # Gate B (LLM service generation)
            prog_dash = dashboard.get(stem) or {}
            gb = prog_dash.get("gate_b") or {}
            stub_count = gb.get("stub_count", 0)
            if stub_count > 0:
                conv_stages.append({
                    "name": "Service Generation (Gate B)",
                    "status": "warning",
                    "detail": f"{stub_count} method(s) stubbed: {', '.join(gb.get('stubbed_methods', []))}",
                })
            else:
                conv_stages.append({"name": "Service Generation (Gate B)", "status": "success"})

            # Gate C (type consistency)
            conv_stages.append({"name": "Type Consistency (Gate C)", "status": "success"})

            # Gate D (compilation)
            comp = comp_programs.get(stem) or {}
            comp_status = comp.get("compilation_status", "UNKNOWN")
            diag_error_count = len(diag_comp_errors)
            telemetry_error_count = max(
                int(healing_telemetry.get("final_error_count") or 0),
                int(healing_telemetry.get("initial_error_count") or 0),
            )
            effective_error_count = (
                comp.get("compilation_errors", 0)
                or len(comp.get("errors") or [])
                or diag_error_count
                or telemetry_error_count
            )
            effective_compilation_failed = comp_status == "FAIL" or effective_error_count > 0
            if comp_status == "PASS" and not effective_compilation_failed:
                conv_stages.append({"name": "Compilation (Gate D)", "status": "success"})
            elif effective_compilation_failed:
                errors = comp.get("errors") or []
                error_msgs = []
                for err in errors[:3]:
                    if isinstance(err, dict):
                        error_msgs.append(err.get("message", ""))
                    elif isinstance(err, str):
                        error_msgs.append(err)
                # Use len(errors) as authoritative count; the
                # ``compilation_errors`` counter can be stale when Gate D
                # writes the summary before the final recompile.
                error_count = effective_error_count
                conv_stages.append({
                    "name": "Compilation (Gate D)",
                    "status": "failed",
                    "detail": f"{error_count} error(s), "
                              f"{comp.get('healing_attempts', 0)} healing attempt(s)",
                    "errors": error_msgs,
                })
            else:
                conv_stages.append({"name": "Compilation (Gate D)", "status": "skipped"})

            # Semantic equivalence
            sem_prog = sem_programs.get(stem) or {}
            sem_cov = sem_prog.get("overall_coverage", 0)
            if sem_prog:
                sem_status = "success" if sem_cov >= 80 else "warning" if sem_cov >= 50 else "failed"
                conv_stages.append({
                    "name": "Semantic Equivalence",
                    "status": sem_status,
                    "detail": f"{sem_cov:.0f}% IR coverage "
                              f"({sem_prog.get('total_matched', 0)}/{sem_prog.get('total_statements', 0)})",
                    "missing": sem_prog.get("missing_operations", [])[:5],
                })

            file_entry.setdefault("stages", []).extend(conv_stages)

            # ── Diagnostic enrichment ────────────────────────────────
            if diag is not None:
                file_entry["diagnostics"] = diag

            # Update file status based on conversion outcome
            outcome = outcomes.get(stem) or {}
            if outcome.get("stop_ship"):
                file_entry["status"] = "failed"
                file_entry["issue"] = f"Conversion stop-ship: {outcome.get('stop_ship_reason', '')}"
            elif effective_compilation_failed:
                file_entry["status"] = "partial"
                file_entry["issue"] = f"Compilation: {effective_error_count} error(s) — open row for details"
            elif stub_count > 0:
                file_entry["status"] = "partial"
                file_entry["issue"] = f"{stub_count} service method(s) stubbed"
            elif comp_status == "PASS":
                file_entry["status"] = "success"
                file_entry["issue"] = None

        # ── Recompute output_counts from enriched file statuses ──────────
        # The original counts were based on analysis artifacts only.
        # After enrichment, file statuses may have changed (e.g. partial due
        # to compilation failure), so we recompute to keep counts consistent.
        files_list = status.get("files") or []
        recount_success = 0
        recount_partial = 0
        recount_failed = 0
        recount_breakdown = {
            "cobol_batch": {"successful": 0, "partial": 0, "failed": 0},
            "cobol_cics": {"successful": 0, "partial": 0, "failed": 0},
            "jcl": {"successful": 0, "partial": 0, "failed": 0},
        }
        for f in files_list:
            ftype = f.get("type", "")
            fstatus = f.get("status", "")
            if ftype in ("copybook",):
                continue  # copybooks are dependencies, not counted
            # Determine breakdown category
            if ftype == "jcl":
                cat = "jcl"
            elif f.get("is_cics"):
                cat = "cobol_cics"
            else:
                cat = "cobol_batch"
            if fstatus == "success":
                recount_success += 1
                recount_breakdown[cat]["successful"] += 1
            elif fstatus == "partial":
                recount_partial += 1
                recount_breakdown[cat]["partial"] += 1
            elif fstatus in ("failed", "metadata_extracted"):
                if fstatus == "metadata_extracted":
                    recount_success += 1  # JCL metadata = success
                    recount_breakdown["jcl"]["successful"] += 1
                else:
                    recount_failed += 1
                    recount_breakdown[cat]["failed"] += 1
            else:
                recount_failed += 1
                recount_breakdown[cat]["failed"] += 1

        output_counts = status.get("output_counts") or {}
        output_counts["successful"] = recount_success
        output_counts["partial"] = recount_partial
        output_counts["failed"] = recount_failed
        output_counts["total"] = recount_success + recount_partial + recount_failed
        # Preserve copybook count from original breakdown
        old_breakdown = output_counts.get("breakdown") or {}
        recount_breakdown["copybooks"] = old_breakdown.get("copybooks", {})
        output_counts["breakdown"] = recount_breakdown
        status["output_counts"] = output_counts

        # Save enriched status
        try:
            status_file.write_text(json.dumps(status, indent=2, default=str), encoding="utf-8")
            self.logger.info(f"Enriched conversion_status.json with health card data")
        except Exception as e:
            self.logger.warning(f"Could not save enriched status: {e}")

        return status

    # ── Diagnostic enrichment methods ────────────────────────────────────

    import re as _re  # local import to avoid top-level change

    _MAVEN_ERROR_RE = None  # lazily compiled

    @staticmethod
    def _get_maven_error_re():
        import re
        if ConversionStatusService._MAVEN_ERROR_RE is None:
            ConversionStatusService._MAVEN_ERROR_RE = re.compile(
                r'\[ERROR\]\s+(/[^:]+\.java):\[(\d+),(\d+)\]\s+(.*)'
            )
        return ConversionStatusService._MAVEN_ERROR_RE

    def _parse_maven_error_lines(self, output_text: str) -> List[Dict[str, Any]]:
        """Regex-parse [ERROR] lines from Maven output into structured error objects.

        Captures continuation ``symbol:`` and ``location:`` lines and appends
        them to the parent error's message.  Non-matching ``[ERROR]`` lines
        produce ``{"java_file": null, "line": null, "message": "<raw>"}``."""
        if not output_text:
            return []

        import re
        pattern = self._get_maven_error_re()
        errors: List[Dict[str, Any]] = []
        current_error: Dict[str, Any] | None = None

        for raw_line in output_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            # Try primary error pattern
            m = pattern.match(line)
            if m:
                current_error = {
                    "java_file": self._relativize_java_path(m.group(1)),
                    "line": int(m.group(2)),
                    "column": int(m.group(3)),
                    "message": m.group(4).strip(),
                }
                errors.append(current_error)
                continue

            # Continuation lines: symbol: / location:
            if current_error and line.startswith("[ERROR]"):
                rest = line[len("[ERROR]"):].strip()
                if rest.startswith("symbol:") or rest.startswith("location:"):
                    current_error["message"] += "; " + rest
                    continue
                # Non-matching [ERROR] line → standalone entry
                errors.append({
                    "java_file": None,
                    "line": None,
                    "column": None,
                    "message": rest or line,
                })
                current_error = None
                continue

            # Non-[ERROR] lines are ignored

        return errors

    def _relativize_java_path(self, abs_path: str) -> str:
        """Convert an absolute Java file path to module-relative form.

        Looks for a segment ending with ``-module`` and returns everything from
        that segment onward.  If no module directory is found, returns the path
        as-is."""
        if not abs_path:
            return abs_path
        import re
        # Match module directory pattern: SOMETHING-module/...
        m = re.search(r'(/[^/]+-module/)', abs_path)
        if m:
            idx = m.start() + 1  # skip leading /
            return abs_path[idx:]
        return abs_path

    def _parse_compilation_errors(
        self,
        comp_programs: Dict[str, Any],
        stem: str,
        gate_e_output: str,
        report: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """Extract structured compilation errors for a program.

        Uses ``compilation_report.programs.<STEM>.errors`` as primary source.
        When empty, falls back to Maven output parsing, then to
        ``gate_d.result.iteration_telemetry`` error count.  Deduplicates by
        ``(java_file, line, message)`` and truncates to 20."""
        comp = comp_programs.get(stem) or {}
        structured_errors = comp.get("errors") or []

        primary: List[Dict[str, Any]] = []
        for err in structured_errors:
            if isinstance(err, dict):
                primary.append({
                    "java_file": self._relativize_java_path(err.get("file") or err.get("java_file") or ""),
                    "line": err.get("line"),
                    "column": err.get("column"),
                    "message": err.get("message", ""),
                    "cobol_paragraph": None,
                })
            elif isinstance(err, str):
                primary.append({
                    "java_file": None,
                    "line": None,
                    "column": None,
                    "message": err,
                    "cobol_paragraph": None,
                })

        maven_errors = self._parse_maven_error_lines(gate_e_output)
        for me in maven_errors:
            me["cobol_paragraph"] = None

        if not primary:
            merged = maven_errors
        else:
            # Supplement: add maven errors not already in primary
            merged = list(primary)
            seen = {
                (e.get("java_file"), e.get("line"), e.get("message"))
                for e in primary
            }
            for me in maven_errors:
                key = (me.get("java_file"), me.get("line"), me.get("message"))
                if key not in seen:
                    merged.append(me)
                    seen.add(key)

        # Fallback: if no errors found but gate_d.result has error count,
        # extract error patterns from gate_d_feedback error_patterns
        if not merged and report:
            gate_d = report.get("gate_d") or {}
            gate_d_result = gate_d.get("result") or {}
            final_err_count = gate_d_result.get("final_error_count", 0) or 0
            if final_err_count > 0:
                # Try to get error patterns from gate_d_feedback in the report
                feedback = report.get("gate_d_feedback") or {}
                if not feedback:
                    # gate_d_feedback might be at top level or nested
                    feedback = gate_d.get("feedback") or {}
                patterns = feedback.get("error_patterns") or []
                for pat in patterns:
                    if isinstance(pat, dict):
                        msg = pat.get("pattern", "")
                        # Skip Maven boilerplate
                        if any(skip in msg for skip in [
                            "COMPILATION ERROR", "Failed to execute goal",
                            "Help", "stack trace", "Re-run Maven",
                            "resume the build", "possible solutions",
                            "correcting the problems", "mvn <args>",
                        ]):
                            continue
                        count = pat.get("count", 1)
                        for _ in range(min(count, 5)):
                            merged.append({
                                "java_file": None,
                                "line": None,
                                "column": None,
                                "message": msg.replace("<path>", "").strip(),
                                "cobol_paragraph": None,
                            })
                # If still no patterns, create placeholder entries from error count
                if not merged and final_err_count > 0:
                    merged.append({
                        "java_file": None,
                        "line": None,
                        "column": None,
                        "message": f"{final_err_count} compilation error(s) detected by Gate D (details in Gate Details tab)",
                        "cobol_paragraph": None,
                    })

        truncated = len(merged) > 20

        # §2.7 — Attach actionable explanation to each error
        for err in merged:
            err["explanation"] = self._explain_compilation_error(err.get("message", ""))

        return {
            "compilation_errors": merged[:20],
            "compilation_errors_truncated": truncated,
        }

    # ── §2.7 — Actionable error explanations ───────────────────────────

    # Pre-compiled patterns (class-level, compiled once)
    _ERROR_EXPLANATION_PATTERNS = None

    @classmethod
    def _get_error_explanation_patterns(cls):
        """Lazily compile regex patterns for error explanation matching."""
        if cls._ERROR_EXPLANATION_PATTERNS is None:
            import re
            cls._ERROR_EXPLANATION_PATTERNS = [
                (re.compile(r'cannot find symbol.*class\s+(\w+)', re.IGNORECASE),
                 lambda m: f"Missing import: The code uses class {m.group(1)} but the import statement is missing."),
                (re.compile(r'incompatible types.*cannot be converted', re.IGNORECASE),
                 lambda m: "Type mismatch: The method returns one type but the caller expects another. Check the COBOL data type mapping."),
                (re.compile(r'cannot be applied to given types', re.IGNORECASE),
                 lambda m: "Wrong arguments: A method is being called with incorrect argument types."),
                (re.compile(r'package\s+\S+\s+does not exist', re.IGNORECASE),
                 lambda m: "Missing dependency: The Maven dependency for this package is not in the module's pom.xml."),
                (re.compile(r'method\s+\w+\s+in class\s+\w+\s+cannot be applied', re.IGNORECASE),
                 lambda m: "Method signature mismatch: The method exists but is being called with wrong parameter types."),
                (re.compile(r'already defined', re.IGNORECASE),
                 lambda m: "Duplicate definition: A variable or method with this name already exists in the same scope."),
                (re.compile(r'missing return statement', re.IGNORECASE),
                 lambda m: "Missing return: The method declares a return type but not all code paths return a value."),
            ]
        return cls._ERROR_EXPLANATION_PATTERNS

    def _explain_compilation_error(self, message: str) -> str:
        """Pattern-match a compilation error and return a human-readable explanation.

        Returns an empty string when no pattern matches."""
        if not message:
            return ""
        for pattern, explanation_fn in self._get_error_explanation_patterns():
            m = pattern.search(message)
            if m:
                return explanation_fn(m)
        return ""

    # ── §2.3 — Conversion quality score ──────────────────────────────

    def _compute_quality_score(
        self,
        comp_status: str,
        sem_coverage_pct: float,
        stub_count: int,
        test_success: bool | None,
    ) -> int:
        """Compute a 0-100 conversion quality score for a program.

        Scoring:
          - Compilation success: 40 points (0 if failed, 40 if passed)
          - Semantic coverage:   30 points (proportional to coverage %)
          - Stub count penalty:  -5 per stub (max -20)
          - Test pass:           10 points (0 if failed, 10 if passed)
        """
        score = 0

        # Compilation: 40 points
        if comp_status == "PASS":
            score += 40

        # Semantic coverage: up to 30 points
        score += int(min(sem_coverage_pct, 100.0) * 30 / 100)

        # Stub penalty: -5 per stub, max -20
        score -= min(stub_count * 5, 20)

        # Test pass: 10 points
        if test_success is True:
            score += 10

        return max(0, min(score, 100))

    def _java_method_to_paragraph(
        self, method_name: str, paragraph_details: List[Dict[str, Any]]
    ) -> str | None:
        """Reverse-map a camelCase Java method name to a COBOL paragraph name.

        Uses the naming convention: strip numeric prefix, camelCase remaining
        parts.  Returns the matched paragraph name or ``None``."""
        if not method_name or not paragraph_details:
            return None

        def _paragraph_to_method(para_name: str) -> str:
            """Forward mapping: 2200-UPDATE-INVENTORY → updateInventory"""
            parts = para_name.split("-")
            # Strip leading numeric prefix
            if parts and parts[0].isdigit():
                parts = parts[1:]
            if not parts:
                return ""
            # camelCase: first part lowercase, rest title-case
            result = parts[0].lower()
            for p in parts[1:]:
                result += p.capitalize()
            return result

        # Reserved word avoidance
        _RESERVED = {"finalize": "doFinalize", "clone": "doClone", "equals": "doEquals"}

        for pd in paragraph_details:
            para_name = pd.get("paragraph_name", "")
            java_name = _paragraph_to_method(para_name)
            # Check reserved word mapping
            java_name = _RESERVED.get(java_name, java_name)
            if java_name == method_name:
                return para_name

        return None

    def _map_error_to_cobol_paragraph(
        self, error: Dict[str, Any], sem_program: Dict[str, Any]
    ) -> None:
        """Set ``cobol_paragraph`` on an error dict by matching Java method to COBOL paragraph.

        Modifies the error dict in-place."""
        java_file = error.get("java_file") or ""
        if "Service.java" not in java_file:
            return

        # Try to extract method name from error message (symbol: / location: context)
        message = error.get("message", "")
        method_name = None

        import re
        # Look for "symbol: method <name>(" pattern
        m = re.search(r'symbol:\s*method\s+(\w+)', message)
        if m:
            method_name = m.group(1)
        else:
            # Look for "symbol: variable <name>" or "symbol: class <name>"
            m = re.search(r'symbol:\s*(?:variable|class)\s+(\w+)', message)
            if m:
                method_name = m.group(1)

        if not method_name:
            return

        paragraph_details = sem_program.get("paragraph_details") or []
        matched = self._java_method_to_paragraph(method_name, paragraph_details)
        if matched:
            error["cobol_paragraph"] = matched

    def _extract_healing_telemetry(self, gate_d: Dict[str, Any]) -> Dict[str, Any] | None:
        """Extract healing telemetry from ``gate_d.result``."""
        if not gate_d:
            return None
        result = gate_d.get("result")
        if not result:
            return None

        iteration_telemetry = result.get("iteration_telemetry") or []
        error_families: Dict[str, int] = {}
        if iteration_telemetry:
            last_iter = iteration_telemetry[-1]
            error_families = last_iter.get("error_families") or {}

        return {
            "iterations_used": result.get("iterations_used", 0),
            "initial_error_count": result.get("initial_error_count", 0),
            "final_error_count": result.get("final_error_count", 0),
            "oscillation_detected": result.get("oscillation_detected", False),
            "error_families": error_families,
            "manual_review_methods": result.get("manual_review_methods") or [],
        }

    def _extract_semantic_gaps(self, sem_program: Dict[str, Any]) -> Dict[str, Any] | None:
        """Extract semantic gap summary from a semantic report program entry."""
        if not sem_program:
            return None
        return {
            "overall_coverage_pct": sem_program.get("overall_coverage", 0),
            "missing_operations": sem_program.get("missing_operations") or [],
            "warning_count": len(sem_program.get("warnings") or []),
        }

    def _extract_paragraph_breakdown(
        self, sem_program: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Extract per-paragraph coverage list from ``paragraph_details``.

        Truncates to 50 entries."""
        if not sem_program:
            return {"paragraph_breakdown": [], "paragraph_breakdown_truncated": False}

        details = sem_program.get("paragraph_details") or []
        breakdown = []
        for pd in details:
            breakdown.append({
                "paragraph_name": pd.get("paragraph_name", ""),
                "coverage_pct": pd.get("coverage_percentage", pd.get("coverage_pct", 0)),
                "matched": pd.get("matched_statements", pd.get("matched", 0)),
                "total": pd.get("total_statements", pd.get("total", 0)),
                "missing_operations": pd.get("missing_operations") or [],
                "is_valid": pd.get("is_valid", True),
            })

        truncated = len(breakdown) > 50
        return {
            "paragraph_breakdown": breakdown[:50],
            "paragraph_breakdown_truncated": truncated,
        }

    def _extract_test_summary(self, test_report: Dict[str, Any]) -> Dict[str, Any] | None:
        """Extract test summary from the testing report."""
        if not test_report:
            return None
        test_result = test_report.get("test_result") or {}
        output = test_result.get("output") or ""
        return {
            "tests_run": test_result.get("tests_run", 0),
            "failures": test_result.get("failures", 0),
            "errors": test_result.get("errors", 0),
            "maven_output_snippet": output[:500] if output else "",
        }

    def _build_diagnostics(
        self,
        stem: str,
        report: Dict[str, Any],
        sem_report: Dict[str, Any],
        test_report: Dict[str, Any],
        wave_plan_data: Dict[str, Any] | None = None,
    ) -> Dict[str, Any] | None:
        """Orchestrate diagnostic assembly for one program.

        Returns a ``diagnostics`` dict or ``None`` if the program is absent
        from the conversion report."""
        outcomes = report.get("program_outcomes") or {}
        comp_programs = (report.get("compilation_report") or {}).get("programs") or {}

        if stem not in outcomes and stem not in comp_programs:
            return None

        # Determine gate_e output for Maven error parsing
        gate_e = report.get("gate_e") or {}
        gate_e_output = (
            (gate_e.get("test_result") or {}).get("output")
            or (test_report.get("test_result") or {}).get("output")
            or ""
        )

        # Compilation errors
        comp_result = self._parse_compilation_errors(comp_programs, stem, gate_e_output, report=report)

        # Semantic report lookup
        sem_programs = {
            p.get("program_name"): p
            for p in sem_report.get("programs") or []
        }
        sem_program = sem_programs.get(stem) or {}

        # Map errors to COBOL paragraphs
        for err in comp_result["compilation_errors"]:
            self._map_error_to_cobol_paragraph(err, sem_program)

        # Gate failure assignment
        comp = comp_programs.get(stem) or {}
        comp_status = comp.get("compilation_status", "UNKNOWN")
        test_result_obj = (test_report.get("test_result") or {})
        test_success = test_result_obj.get("success")

        gate_failed = None
        if comp_status == "FAIL" or comp_result["compilation_errors"]:
            gate_failed = "Compilation (Gate D)"
        elif comp_status == "PASS" and test_success is False:
            gate_failed = "Testing (Gate E)"

        # Healing telemetry
        gate_d = report.get("gate_d") or {}
        healing = self._extract_healing_telemetry(gate_d)

        # Semantic gaps
        semantic_gaps = self._extract_semantic_gaps(sem_program) if sem_program else None

        # Paragraph breakdown
        para_result = self._extract_paragraph_breakdown(sem_program)

        # Test summary
        test_summary = None
        if gate_failed == "Testing (Gate E)" or test_report:
            test_summary = self._extract_test_summary(test_report)

        diagnostics = {
            "gate_failed": gate_failed,
            "compilation_errors": comp_result["compilation_errors"],
            "compilation_errors_truncated": comp_result["compilation_errors_truncated"],
            "semantic_gaps": semantic_gaps,
            "healing_telemetry": healing,
            "paragraph_breakdown": para_result["paragraph_breakdown"],
            "paragraph_breakdown_truncated": para_result["paragraph_breakdown_truncated"],
            "test_summary": test_summary,
        }

        # §2.3 — Compute quality score
        sem_cov = sem_program.get("overall_coverage", 0) if sem_program else 0
        dashboard = (report.get("dashboard") or {}).get("per_program") or {}
        prog_dash = dashboard.get(stem) or {}
        stub_count = (prog_dash.get("gate_b") or {}).get("stub_count", 0)
        diagnostics["quality_score"] = self._compute_quality_score(
            "FAIL" if comp_result["compilation_errors"] else comp_status,
            sem_cov,
            stub_count,
            test_success,
        )

        # §1.5 / §2.10 — Retry history and count from wave plan
        retry_history = []
        retry_count = 0
        if wave_plan_data:
            conv_statuses = wave_plan_data.get("conversion_statuses") or {}
            prog_entry = conv_statuses.get(stem)
            if prog_entry is None:
                # Case-insensitive lookup
                for key, val in conv_statuses.items():
                    if key.upper() == stem.upper():
                        prog_entry = val
                        break
            if prog_entry:
                history = prog_entry.get("history") or []
                for h in history:
                    entry = {
                        "timestamp": h.get("timestamp", ""),
                        "action": h.get("action", "convert"),
                        "strategy": h.get("strategy", ""),
                        "status": h.get("status", "UNKNOWN"),
                    }
                    retry_history.append(entry)
                    if h.get("action") == "retry":
                        retry_count += 1
        diagnostics["retry_history"] = retry_history
        diagnostics["retry_count"] = retry_count

        return diagnostics

    # ── End diagnostic enrichment methods ─────────────────────────────

    def _build_health_card_from_reports(
        self,
        report: Dict[str, Any],
        sem_report: Dict[str, Any],
        test_report: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Build a health card summary from conversion engine reports."""
        compile_ok = report.get("gate_d_maven_compile_ok")
        sem_coverage = sem_report.get("overall_coverage_pct", 0)
        test_result = test_report.get("test_result") or {}
        test_ok = test_result.get("success")

        if compile_ok and sem_coverage >= 80 and test_ok is not False:
            overall = "healthy"
        elif compile_ok and sem_coverage >= 50:
            overall = "needs_review"
        else:
            overall = "needs_attention"

        dashboard = report.get("dashboard") or {}
        per_prog = dashboard.get("per_program") or {}
        total_stubs = sum(p.get("gate_b", {}).get("stub_count", 0) for p in per_prog.values())
        total_llm = sum(p.get("llm_calls", 0) for p in per_prog.values())

        gates = []

        # Gate 0
        ir_keys = report.get("ir_program_keys") or []
        gates.append({"gate": "IR Validation", "status": "pass" if ir_keys else "skip",
                       "detail": f"{len(ir_keys)} program(s)"})

        # Gate A + Maven
        maven_val = report.get("maven_module_validation") or {}
        maven_errs = len(maven_val.get("errors", []))
        maven_fixes = len(maven_val.get("fixes_applied", []))
        gates.append({"gate": "Code Generation", "status": "pass" if maven_errs == 0 else "warning",
                       "detail": f"{maven_errs} POM error(s), {maven_fixes} auto-fix(es)",
                       "items": (maven_val.get("errors", []) + maven_val.get("warnings", []))[:5]})

        # Gate B
        gates.append({"gate": "LLM Service Generation", "status": "pass" if total_stubs == 0 else "warning",
                       "detail": f"{total_llm} LLM call(s), {total_stubs} stub(s)"})

        # Gate C
        gate_c = report.get("gate_c_phase8_report") or {}
        gates.append({"gate": "Type Consistency", "status": "pass" if gate_c.get("phase8_ran") else "skip",
                       "detail": f"{gate_c.get('fixes_applied', 0)} fix(es)"})

        # Gate D
        gates.append({"gate": "Compilation + Healing", "status": "pass" if compile_ok else "fail",
                       "detail": "compile OK" if compile_ok else "compile FAILED"})

        # Semantic
        gates.append({"gate": "Semantic Equivalence", "status": "pass" if sem_coverage >= 80 else "warning" if sem_coverage >= 50 else "fail",
                       "detail": f"{sem_coverage:.0f}% IR coverage"})

        # Gate E
        gen_tests = len(test_report.get("generated_tests", []))
        gates.append({"gate": "Testing", "status": "pass" if test_ok else "fail" if test_ok is False else "skip",
                       "detail": f"{gen_tests} test(s)"})

        # Lint
        lint = report.get("architecture_lint_messages") or []
        gates.append({"gate": "Architecture Lint", "status": "pass" if not lint else "warning",
                       "detail": f"{len(lint)} violation(s)", "items": lint[:5]})

        return {
            "overall_status": overall,
            "gates": gates,
            "summary": {
                "programs_converted": len(report.get("program_outcomes") or {}),
                "compile_success": compile_ok,
                "semantic_coverage_pct": round(sem_coverage, 1),
                "tests_passed": test_ok,
                "total_llm_calls": total_llm,
                "total_stubs": total_stubs,
            },
        }
