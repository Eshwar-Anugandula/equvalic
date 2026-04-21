"""
Project DNA Service

Generates executive summary dashboard with business metrics:
- Hero metrics (programs, LOC, complexity, effort)
- System anatomy (program breakdown, complexity distribution)
- Business impact (financial, readiness, risk, roadmap)
"""
from pathlib import Path
from typing import Dict, List, Any, Tuple, Optional
import json
from datetime import datetime
from utils.system_logging import SystemLogger

logger = SystemLogger("services.project_dna")


class ProjectDnaService:
    """Service for generating Project DNA dashboard data"""
    
    def __init__(self):
        self.logger = logger
    
    def generate_project_dna(
        self,
        project_id: str,
        project_dir: Path,
        raw_project_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate complete Project DNA dashboard data.
        
        Args:
            project_id: Project identifier (may be UUID)
            project_dir: Project directory path
            raw_project_name: Stored/dir name for display (e.g. test1_393df018) so we show "test1"
            
        Returns:
            Dictionary with hero metrics, system anatomy, and business impact
        """
        try:
            if not project_dir.exists():
                return {
                    "success": False,
                    "error": f"Project directory not found: {project_dir}"
                }
            
            # Store project_dir for use in helper methods
            self._current_project_dir = project_dir
            
            # Load analysis artifacts
            classification_report = self._load_classification_report(project_dir)
            dependency_graph = self._load_dependency_graph(project_dir)
            
            # Extract programs from classification report
            programs = self._extract_programs_from_classification(classification_report, project_dir)
            
            if not programs:
                return {
                    "success": False,
                    "error": "No programs found in classification report"
                }
            
            # Calculate hero metrics
            hero_metrics = self._calculate_hero_metrics(programs, dependency_graph)
            
            # Generate system anatomy (pass project_dir for file scanning)
            system_anatomy = self._generate_system_anatomy(programs, classification_report, project_dir)
            
            # Calculate business impact
            business_impact = self._calculate_business_impact(programs, dependency_graph)
            
            # Build response (use raw_project_name so UUID project_id shows as "test1")
            dna_data = {
                "success": True,
                "project_id": project_id,
                "project_name": self._extract_project_name(
                    project_id, classification_report, raw_project_name=raw_project_name
                ),
                "generated_at": datetime.now().isoformat(),
                "hero_metrics": hero_metrics,
                "system_anatomy": system_anatomy,
                "dependency_graph": self._simplify_dependency_graph(dependency_graph),
                "business_impact": business_impact
            }
            
            # Save to disk
            self._save_dna_to_disk(project_dir, dna_data)
            
            return dna_data
            
        except Exception as e:
            self.logger.error(f"Error generating Project DNA: {e}")
            return {
                "success": False,
                "error": str(e)
            }

    
    def _load_classification_report(self, project_dir: Path) -> Dict:
        """Load classification report"""
        try:
            report_file = project_dir / "analysis" / "classification_report.json"
            if report_file.exists():
                with open(report_file) as f:
                    return json.load(f)
            return {}
        except Exception as e:
            self.logger.warning(f"Could not load classification report: {e}")
            return {}
    
    def _normalize_display_name(self, raw: str) -> str:
        """
        Return a human-readable project name by stripping trailing _<id> suffix.
        e.g. 'test1_34676b75' -> 'test1', 'my_project_abc12def' -> 'my_project'.
        """
        if not raw or not isinstance(raw, str):
            return raw or "Project"
        s = raw.strip()
        if "_" in s:
            # Strip trailing _xxxxxxxx (hex/uuid-like suffix, typically 6-12 chars)
            parts = s.rsplit("_", 1)
            if len(parts) == 2:
                suffix = parts[1]
                if len(suffix) >= 6 and len(suffix) <= 12 and all(
                    c in "0123456789abcdefABCDEF" for c in suffix
                ):
                    s = parts[0]
        return s.replace("_", " ").replace("-", " ").strip() or raw

    def _extract_project_name(
        self,
        project_id: str,
        classification_report: Dict,
        raw_project_name: Optional[str] = None,
    ) -> str:
        """Extract human-readable project name; prefer raw_project_name (dir/stored name) over project_id (may be UUID)."""
        raw = None
        if raw_project_name:
            raw = raw_project_name
        if not raw and classification_report and classification_report.get("project_name"):
            raw = classification_report["project_name"]
        if not raw:
            raw = project_id or ""
        name = self._normalize_display_name(raw)
        return name if name else "Project"
    
    def _load_dependency_graph(self, project_dir: Path) -> Dict:
        """Load dependency graph"""
        try:
            # Try multiple possible locations
            possible_paths = [
                project_dir / "analysis" / "project_dependency_graph.json",
                project_dir / "analysis" / "analysis" / "project_dependency_graph.json",
            ]
            
            for graph_file in possible_paths:
                if graph_file.exists():
                    with open(graph_file) as f:
                        return json.load(f)
            
            self.logger.warning(f"Dependency graph not found in any expected location")
            return {"nodes": [], "edges": []}
        except Exception as e:
            self.logger.warning(f"Could not load dependency graph: {e}")
            return {"nodes": [], "edges": []}
    
    def _extract_programs_from_classification(self, classification_report: Dict, project_dir: Path) -> List[Dict]:
        """Extract program list from classification report and IR files"""
        programs = []
        
        # Get program names from classification report
        programs_by_env = classification_report.get('programs_by_environment', {})
        all_program_names = set()
        for env, prog_list in programs_by_env.items():
            all_program_names.update(prog_list)
        
        # Load IR files to get detailed program info
        analysis_dir = project_dir / "analysis" / "analysis"
        if analysis_dir.exists():
            for prog_dir in analysis_dir.glob("batch_*"):
                program_name = prog_dir.name.replace("batch_", "")
                
                # Load IR file
                ir_file = prog_dir / "ir" / "IR.json"
                if ir_file.exists():
                    try:
                        with open(ir_file) as f:
                            ir_data = json.load(f)
                        
                        # Extract program info
                        program_info = {
                            'program_name': program_name,
                            'execution_environment': self._determine_execution_env(ir_data),
                            'data_access_pattern': self._determine_data_access(ir_data),
                            'complexity': self._determine_complexity(ir_data),
                            'lines_of_code': self._count_loc(prog_dir),
                            'sql_statement_count': self._count_sql_statements(ir_data),
                            'file_operation_count': len(ir_data.get('io', {}).get('files', [])),
                            'dependencies': len(ir_data.get('dependencies', [])),
                            # New: comprehensive complexity metrics
                            'complexity_metrics': ir_data.get('metadata', {}).get('complexity', {}),
                            'copybooks': ir_data.get('metadata', {}).get('copybook_dependencies', []),
                            'cics_commands_count': len(ir_data.get('metadata', {}).get('dialects', {}).get('cics', {}).get('commands', [])),
                            'sql_tables': ir_data.get('metadata', {}).get('sql_statements', {}).get('tables', []) if isinstance(ir_data.get('metadata', {}).get('sql_statements', {}), dict) else []
                        }
                        programs.append(program_info)
                    except Exception as e:
                        self.logger.warning(f"Could not load IR for {program_name}: {e}")
        
        return programs
    
    def _determine_execution_env(self, ir_data: Dict) -> str:
        """Determine execution environment from IR"""
        # Check multiple indicators for CICS
        if ir_data.get('uses_cics'):
            return 'ONLINE_CICS'
        
        if ir_data.get('program_type') == 'CICS_ONLINE':
            return 'ONLINE_CICS'
        
        # Check for CICS commands in the code
        cics_commands = ir_data.get('cics_commands', [])
        if cics_commands and len(cics_commands) > 0:
            return 'ONLINE_CICS'
        
        # Check metadata for CICS indicators
        metadata = ir_data.get('metadata', {})
        if metadata.get('uses_cics') or metadata.get('is_cics'):
            return 'ONLINE_CICS'
        
        return 'BATCH'
    
    def _count_sql_statements(self, ir_data: Dict) -> int:
        """Count SQL statements from IR (RCA #10: check metadata.dialects.db2)."""
        n = 0
        if isinstance(ir_data.get('sql_statements'), list):
            n = len(ir_data['sql_statements'])
        elif isinstance(ir_data.get('sql_statements'), dict):
            n = len(ir_data.get('sql_statements', {}).get('statements', [])) or 0
            if n == 0:
                n = ir_data.get('sql_statements', {}).get('count', 0) or 0
        db2 = (ir_data.get('metadata') or {}).get('dialects', {}).get('db2', {})
        if db2:
            n = max(n, len(db2.get('statements') or []))
        sql_meta = (ir_data.get('metadata') or {}).get('sql_statements', {})
        if isinstance(sql_meta, dict):
            n = max(n, sql_meta.get('count', 0) or 0)
        return n

    def _determine_data_access(self, ir_data: Dict) -> str:
        """Determine data access pattern from IR (RCA #10: detect DB2/SQL from metadata)."""
        sql_count = len(ir_data.get('sql_statements', []) or [])
        if isinstance(ir_data.get('sql_statements'), dict):
            sql_count = len(ir_data.get('sql_statements', {}).get('statements', [])) or 0
        # RCA #10: Check metadata.dialects.db2 for embedded SQL
        db2 = (ir_data.get('metadata') or {}).get('dialects', {}).get('db2', {})
        if db2:
            stmts = db2.get('statements') or []
            sql_count = max(sql_count, len(stmts))
        sql_meta = (ir_data.get('metadata') or {}).get('sql_statements', {})
        if isinstance(sql_meta, dict) and sql_meta.get('count', 0) > 0:
            sql_count = max(sql_count, sql_meta.get('count', 0))
        file_count = len(ir_data.get('io', {}).get('files', []))
        
        if sql_count > 5 and file_count < 3:
            return 'SQL_HEAVY'
        elif file_count > 5 and sql_count < 3:
            return 'FILE_HEAVY'
        elif sql_count > 0 or file_count > 0:
            return 'MIXED'
        return 'NONE'
    
    def _determine_complexity(self, ir_data: Dict) -> str:
        """Determine complexity from IR using all three metrics"""
        try:
            metadata = ir_data.get('metadata', {})
            complexity_metrics = metadata.get('complexity', {})
            
            # If we have comprehensive metrics, use them
            if complexity_metrics and 'overall_level' in complexity_metrics:
                level = complexity_metrics['overall_level']
                # Map overall_level to LOW/MEDIUM/HIGH
                if level in ('LOW', 'TRIVIAL', 'SIMPLE'):
                    return 'LOW'
                elif level in ('HIGH', 'COMPLEX', 'HIGHLY_COMPLEX', 'VERY_HIGH'):
                    return 'HIGH'
                else:
                    return 'MEDIUM'
            
            # Fallback to simple heuristic based on control flow
            control_flow = ir_data.get('control_flow', {})
            paragraphs = control_flow.get('paragraphs', [])
            
            if len(paragraphs) < 5:
                return 'LOW'
            elif len(paragraphs) < 15:
                return 'MEDIUM'
            return 'HIGH'
        except Exception as e:
            self.logger.warning(f"Could not determine complexity: {e}")
            return 'MEDIUM'
    
    def _count_loc(self, prog_dir: Path) -> int:
        """Count lines of code from preprocessed file"""
        preprocessed_dir = prog_dir / "preprocessed"
        if preprocessed_dir.exists():
            for file in preprocessed_dir.glob("*.cbl"):
                try:
                    with open(file) as f:
                        return len(f.readlines())
                except:
                    pass
        return 500  # Default estimate
    
    def _calculate_hero_metrics(self, programs: List[Dict], dependency_graph: Dict) -> Dict:
        """Calculate hero metrics (5 cards)"""
        total_programs = len(programs)
        
        # Count by type
        batch_count = sum(1 for p in programs if p.get('execution_environment') == 'BATCH')
        cics_count = sum(1 for p in programs if p.get('execution_environment') == 'ONLINE_CICS')
        mixed_count = total_programs - batch_count - cics_count
        
        # Total LOC
        total_loc = sum(p.get('lines_of_code', 0) for p in programs)
        
        # Dead code
        dead_code_pct, _ = self._calculate_dead_code_percentage(dependency_graph, programs)
        active_loc_pct = 100 - dead_code_pct
        
        # Complexity score
        complexity_score = self._calculate_complexity_score(programs)
        
        # Complexity distribution
        low_count = sum(1 for p in programs if p.get('complexity') == 'LOW')
        medium_count = sum(1 for p in programs if p.get('complexity') == 'MEDIUM')
        high_count = sum(1 for p in programs if p.get('complexity') == 'HIGH')
        
        # Migration effort
        migration_effort_months = self._calculate_migration_effort(programs)
        
        # Copybook and BMS counts from source files
        file_breakdown = self._scan_project_files(self._current_project_dir)
        self.logger.info(f"File breakdown from sources: {file_breakdown}")
        copybook_count = file_breakdown.get('cpy', 0) + file_breakdown.get('copy', 0)
        bms_count = file_breakdown.get('bms', 0)
        jcl_count = file_breakdown.get('jcl', 0) + file_breakdown.get('job', 0)
        
        return {
            "total_programs": total_programs,
            "program_breakdown": {
                "batch": batch_count,
                "cics": cics_count,
                "mixed": mixed_count
            },
            "total_loc": total_loc,
            "active_loc_pct": round(active_loc_pct, 1),
            "dead_code_pct": round(dead_code_pct, 1),
            "complexity_score": complexity_score,
            "complexity_distribution": {
                "low": low_count,
                "medium": medium_count,
                "high": high_count
            },
            "migration_effort_months": migration_effort_months,
            "copybook_count": copybook_count,
            "bms_count": bms_count,
            "jcl_count": jcl_count,
            "total_artifacts": total_programs + copybook_count + bms_count + jcl_count
        }

    
    def _generate_system_anatomy(self, programs: List[Dict], classification_report: Dict, project_dir: Path) -> Dict:
        """Generate system anatomy data from programs"""
        # Count programs by type from the programs list
        batch_count = 0
        cics_count = 0
        ims_count = 0
        mixed_count = 0
        
        low_complexity = 0
        medium_complexity = 0
        high_complexity = 0
        
        sql_heavy = 0
        file_heavy = 0
        mixed_access = 0
        none_access = 0
        
        for prog in programs:
            # Program type - check execution_environment field
            exec_env = prog.get('execution_environment', 'BATCH').upper()
            if 'CICS' in exec_env or exec_env == 'ONLINE_CICS':
                cics_count += 1
            elif 'IMS' in exec_env:
                ims_count += 1
            elif 'BATCH' in exec_env:
                batch_count += 1
            else:
                # Default to batch if not specified
                batch_count += 1
            
            # Complexity
            complexity = prog.get('complexity', 'MEDIUM').upper()
            if complexity == 'LOW':
                low_complexity += 1
            elif complexity == 'HIGH':
                high_complexity += 1
            else:
                medium_complexity += 1
            
            # Data access - use correct field names
            sql_count = prog.get('sql_statement_count', 0)
            file_count = prog.get('file_operation_count', 0)
            
            if sql_count > 10:
                sql_heavy += 1
            elif file_count > 10:
                file_heavy += 1
            elif sql_count > 0 or file_count > 0:
                mixed_access += 1
            else:
                none_access += 1
        
        # Get dynamic file breakdown by scanning actual files
        file_breakdown = self._scan_project_files(project_dir)
        
        return {
            "file_breakdown": file_breakdown,
            "program_breakdown": {
                "batch": batch_count,
                "cics": cics_count,
                "ims": ims_count,
                "mixed": mixed_count
            },
            "complexity_distribution": {
                "low": low_complexity,
                "medium": medium_complexity,
                "high": high_complexity
            },
            "data_access_patterns": {
                "sql_heavy": sql_heavy,
                "file_heavy": file_heavy,
                "mixed": mixed_access,
                "none": none_access
            }
        }
    
    def _simplify_dependency_graph(self, dependency_graph: Dict) -> Dict:
        """Simplify dependency graph for visualization"""
        # Limit to 50 nodes for performance
        nodes = dependency_graph.get('nodes', [])[:50]
        edges = dependency_graph.get('edges', [])
        
        # Normalize edge format (from/to → source/target for D3.js)
        normalized_edges = []
        for edge in edges:
            normalized_edge = {
                "source": edge.get('from', edge.get('source')),
                "target": edge.get('to', edge.get('target')),
                "type": edge.get('type', 'CALL')
            }
            normalized_edges.append(normalized_edge)
        
        # Filter edges to only include nodes in the limited set
        node_ids = {n['id'] for n in nodes}
        filtered_edges = [
            e for e in normalized_edges 
            if e.get('source') in node_ids and e.get('target') in node_ids
        ][:100]
        
        return {
            "nodes": nodes,
            "edges": filtered_edges
        }
    
    def _calculate_file_breakdown(self, classification_report: Dict) -> Dict:
        """
        Calculate file breakdown by scanning actual files in the project directory.
        Groups files by their extensions dynamically.
        """
        # This will be called from generate_project_dna which has access to project_dir
        # We need to pass project_dir to this method
        return {}
    
    def _scan_project_files(self, project_dir: Path) -> Dict:
        """
        Scan ONLY the sources directory for uploaded files.
        Returns dynamic breakdown based on actual source file extensions.
        Excludes analysis artifacts (JSON, logs, etc.)
        """
        file_counts = {}
        
        try:
            # Only scan the sources directory where uploaded files are stored
            sources_dir = project_dir / "sources"
            
            if not sources_dir.exists():
                self.logger.warning(f"Sources directory not found: {sources_dir}")
                return file_counts
            
            # Recursively scan only source files
            for file_path in sources_dir.rglob("*"):
                if not file_path.is_file():
                    continue
                
                # Skip hidden files and directories
                if any(part.startswith('.') for part in file_path.parts):
                    continue
                
                # Get file extension (without the dot)
                ext = file_path.suffix.lower()
                if ext:
                    ext = ext[1:]  # Remove the leading dot
                else:
                    ext = 'no_extension'
                
                # Count by extension
                if ext in file_counts:
                    file_counts[ext] += 1
                else:
                    file_counts[ext] = 1
            
            return file_counts
            
        except Exception as e:
            self.logger.warning(f"Error scanning project files: {e}")
            return file_counts

    
    def _calculate_business_impact(self, programs: List[Dict], dependency_graph: Dict) -> Dict:
        """Calculate business impact metrics"""
        total_loc = sum(p.get('lines_of_code', 0) for p in programs)
        
        # Financial impact
        financial = self._calculate_financial_impact(programs, total_loc)
        
        # Modernization readiness
        readiness = self._calculate_modernization_readiness(programs, dependency_graph)
        
        # Risk mitigation
        risk_mitigation = self._calculate_risk_mitigation(programs, dependency_graph)
        
        # Migration roadmap
        roadmap = self._generate_migration_roadmap(programs)
        
        # Competitive advantage
        competitive_advantage = self._generate_competitive_advantage()
        
        # Complexity analysis
        complexity_analysis = self._analyze_program_complexity(programs)
        
        return {
            "financial": financial,
            "modernization_readiness": readiness,
            "risk_mitigation": risk_mitigation,
            "roadmap": roadmap,
            "competitive_advantage": competitive_advantage,
            "complexity_analysis": complexity_analysis
        }
    
    def _calculate_financial_impact(self, programs: List[Dict], total_loc: int) -> Dict:
        """Calculate financial impact (cost savings, ROI)"""
        # Migration effort and cost
        migration_effort_months = self._calculate_migration_effort(programs)
        cost_per_month = 100000  # $100K per person-month
        migration_cost = migration_effort_months * cost_per_month
        
        # Cost savings calculation
        cost_savings = self._calculate_cost_savings(total_loc)
        annual_savings = cost_savings['annual_savings']
        
        # ROI calculation
        roi_data = self._calculate_roi(annual_savings, migration_cost)
        
        return {
            "annual_savings": int(annual_savings),
            "mainframe_annual_cost": int(cost_savings['mainframe_annual']),
            "cloud_annual_cost": int(cost_savings['cloud_annual']),
            "migration_cost": int(migration_cost),
            "migration_effort_months": migration_effort_months,
            "cost_per_month": cost_per_month,
            "roi_percentage": roi_data['roi_percentage'],
            "payback_years": roi_data['payback_years'],
            "npv_5year": int(roi_data['npv_5year'])
        }
    
    def _calculate_modernization_readiness(self, programs: List[Dict], dependency_graph: Dict) -> Dict:
        """Calculate modernization readiness score"""
        # Quality score (0-100)
        quality_score = 100
        
        # Dead code penalty
        dead_code_pct, _ = self._calculate_dead_code_percentage(dependency_graph, programs)
        quality_score -= (dead_code_pct / 10) * 10  # -10 points per 10% dead code
        
        # Missing dependencies penalty
        missing_deps_count, _ = self._calculate_missing_dependencies(dependency_graph, programs)
        quality_score -= missing_deps_count * 5  # -5 points per missing dep
        
        # Complexity penalty
        high_complexity_count = sum(1 for p in programs if p.get('complexity') == 'HIGH')
        high_complexity_pct = (high_complexity_count / len(programs)) * 100
        if high_complexity_pct > 50:
            quality_score -= 20
        
        # SQL usage bonus
        sql_heavy_count = sum(1 for p in programs if p.get('data_access_pattern') == 'SQL_HEAVY')
        sql_heavy_pct = (sql_heavy_count / len(programs)) * 100
        if sql_heavy_pct > 50:
            quality_score += 10
        
        # CICS usage bonus
        cics_count = sum(1 for p in programs if p.get('execution_environment') == 'ONLINE_CICS')
        if cics_count > 0:
            quality_score += 5
        
        quality_score = max(0, min(100, quality_score))  # Clamp to 0-100
        
        # Risk level
        if quality_score > 70:
            risk_level = "LOW"
            readiness_status = "READY"
        elif quality_score >= 40:
            risk_level = "MEDIUM"
            readiness_status = "NEEDS_PREPARATION"
        else:
            risk_level = "HIGH"
            readiness_status = "HIGH_RISK"
        
        return {
            "quality_score": round(quality_score, 1),
            "risk_level": risk_level,
            "readiness_status": readiness_status
        }

    
    def _calculate_risk_mitigation(self, programs: List[Dict], dependency_graph: Dict) -> Dict:
        """Calculate risk mitigation metrics"""
        dead_code_pct, dead_programs = self._calculate_dead_code_percentage(dependency_graph, programs)
        missing_deps_count, missing_deps = self._calculate_missing_dependencies(dependency_graph, programs)
        high_complexity_count = sum(1 for p in programs if p.get('complexity') == 'HIGH')
        cics_count = sum(1 for p in programs if p.get('execution_environment') == 'ONLINE_CICS')
        
        # Get empty/placeholder files count from skipped programs
        empty_files_count = self._get_empty_files_count()
        
        # Get orphaned paragraphs count across all programs
        orphaned_paragraphs_count = self._get_orphaned_paragraphs_count()
        
        return {
            "dead_code_pct": round(dead_code_pct, 1),
            "dead_programs": dead_programs,
            "missing_dependencies": missing_deps_count,
            "missing_deps_list": missing_deps[:10],  # Limit to 10
            "high_complexity_count": high_complexity_count,
            "cics_programs": cics_count,
            "empty_files_count": empty_files_count,
            "orphaned_paragraphs_count": orphaned_paragraphs_count  # NEW
        }
    
    def _generate_migration_roadmap(self, programs: List[Dict]) -> Dict:
        """Generate 3-phase migration roadmap"""
        # Categorize programs by complexity
        low_programs = [p for p in programs if p.get('complexity') == 'LOW']
        medium_programs = [p for p in programs if p.get('complexity') == 'MEDIUM']
        high_programs = [p for p in programs if p.get('complexity') == 'HIGH']
        
        # Calculate effort per phase
        total_effort = self._calculate_migration_effort(programs)
        phase1_effort = self._calculate_migration_effort(low_programs)
        phase2_effort = self._calculate_migration_effort(medium_programs)
        phase3_effort = self._calculate_migration_effort(high_programs)
        
        # Calculate effort percentages
        phase1_pct = (phase1_effort / total_effort * 100) if total_effort > 0 else 0
        phase2_pct = (phase2_effort / total_effort * 100) if total_effort > 0 else 0
        phase3_pct = (phase3_effort / total_effort * 100) if total_effort > 0 else 0
        
        return {
            "phase1": {
                "name": "Low-Hanging Fruit",
                "duration_months": round(phase1_effort, 1),
                "programs": len(low_programs),
                "effort_pct": round(phase1_pct, 1),
                "risk": "LOW",
                "description": "Simple programs with no dependencies. Quick wins for stakeholder confidence."
            },
            "phase2": {
                "name": "Core Business Logic",
                "duration_months": round(phase2_effort, 1),
                "programs": len(medium_programs),
                "effort_pct": round(phase2_pct, 1),
                "risk": "MEDIUM",
                "description": "Medium complexity, SQL-heavy programs. Critical business functionality."
            },
            "phase3": {
                "name": "Complex Programs",
                "duration_months": round(phase3_effort, 1),
                "programs": len(high_programs),
                "effort_pct": round(phase3_pct, 1),
                "risk": "HIGH",
                "description": "High complexity, CICS, many dependencies. Requires expert resources."
            }
        }
    
    def _generate_competitive_advantage(self) -> Dict:
        """Generate competitive advantage metrics"""
        return {
            "agility": {
                "deployment_frequency": "10x faster",
                "time_to_market": "50% reduction",
                "developer_productivity": "3x increase"
            },
            "scalability": {
                "cloud_native": True,
                "auto_scaling": True,
                "multi_region": True,
                "cost_model": "Pay-per-use"
            },
            "innovation": {
                "modern_stack": ["Java", "Spring Boot", "Microservices"],
                "api_first": True,
                "devops_ready": True,
                "ci_cd": "Automated pipelines"
            }
        }

    
    # ========== Metric Calculation Helpers ==========
    
    def _calculate_dead_code_percentage(self, dependency_graph: Dict, programs: List[Dict]) -> Tuple[float, List[str]]:
        """
        Calculate dead code percentage.
        Dead code = programs with no incoming edges and no entry point markers.
        """
        called_programs = set()
        for edge in dependency_graph.get('edges', []):
            if edge.get('type') == 'CALL':
                called_programs.add(edge.get('target'))
        
        # Check for entry points (batch jobs, CICS transactions)
        entry_points = set()
        for program in programs:
            # Batch programs are entry points
            if program.get('execution_environment') == 'BATCH':
                entry_points.add(program.get('program_name'))
            # CICS programs are entry points
            if program.get('execution_environment') == 'ONLINE_CICS':
                entry_points.add(program.get('program_name'))
        
        # Dead code = not called and not entry point
        dead_programs = []
        for program in programs:
            name = program.get('program_name')
            if name not in called_programs and name not in entry_points:
                dead_programs.append(name)
        
        dead_code_pct = (len(dead_programs) / len(programs)) * 100 if programs else 0
        return dead_code_pct, dead_programs
    
    def _calculate_missing_dependencies(self, dependency_graph: Dict, programs: List[Dict]) -> Tuple[int, List[Dict]]:
        """
        Calculate missing dependencies.
        Missing = CALL edges pointing to non-existent programs.
        """
        program_names = {p.get('program_name') for p in programs}
        missing_deps = []
        
        for edge in dependency_graph.get('edges', []):
            if edge.get('type') == 'CALL':
                target = edge.get('target')
                if target not in program_names:
                    missing_deps.append({
                        'caller': edge.get('source'),
                        'missing_program': target
                    })
        
        return len(missing_deps), missing_deps
    
    def _calculate_complexity_score(self, programs: List[Dict]) -> float:
        """
        Calculate weighted average complexity score (0-100).
        Low = 100, Medium = 50, High = 0
        """
        complexity_weights = {'LOW': 100, 'MEDIUM': 50, 'HIGH': 0}
        
        total_score = 0
        for program in programs:
            complexity = program.get('complexity', 'MEDIUM')
            total_score += complexity_weights.get(complexity, 50)
        
        avg_score = total_score / len(programs) if programs else 50
        return round(avg_score, 1)
    
    def _calculate_migration_effort(self, programs: List[Dict]) -> float:
        """
        Calculate migration effort in person-months.
        Low: 0.5 person-days per 1000 LOC
        Medium: 1.0 person-days per 1000 LOC
        High: 2.0 person-days per 1000 LOC
        """
        effort_rates = {'LOW': 0.5, 'MEDIUM': 1.0, 'HIGH': 2.0}
        
        total_days = 0
        for program in programs:
            loc = program.get('lines_of_code', 500)
            complexity = program.get('complexity', 'MEDIUM')
            rate = effort_rates.get(complexity, 1.0)
            
            days = (loc / 1000) * rate
            total_days += days
        
        # Convert to person-months (20 working days per month)
        person_months = total_days / 20
        return round(person_months, 1)
    
    def _calculate_cost_savings(self, total_loc: int) -> Dict:
        """
        Calculate annual cost savings.
        
        Mainframe cost model:
        - License: $1000 per MIPS per month
        - MIPS usage: 1 MIPS per 100K LOC
        - Infrastructure: 30% of license cost
        - Maintenance: 20% of license cost
        
        Cloud cost model:
        - Compute: $500 per month (auto-scaling)
        - Storage: $100 per month
        - Maintenance: 10% of compute cost
        """
        # Mainframe costs
        mips_needed = total_loc / 100000
        mainframe_license_monthly = mips_needed * 1000
        mainframe_infra_monthly = mainframe_license_monthly * 0.3
        mainframe_maint_monthly = mainframe_license_monthly * 0.2
        mainframe_total_monthly = mainframe_license_monthly + mainframe_infra_monthly + mainframe_maint_monthly
        
        # Cloud costs
        cloud_compute_monthly = 500
        cloud_storage_monthly = 100
        cloud_maint_monthly = cloud_compute_monthly * 0.1
        cloud_total_monthly = cloud_compute_monthly + cloud_storage_monthly + cloud_maint_monthly
        
        # Annual savings
        annual_savings = (mainframe_total_monthly - cloud_total_monthly) * 12
        
        return {
            'mainframe_annual': mainframe_total_monthly * 12,
            'cloud_annual': cloud_total_monthly * 12,
            'annual_savings': annual_savings
        }
    
    def _calculate_roi(self, annual_savings: float, migration_cost: float) -> Dict:
        """
        Calculate ROI metrics.
        ROI = (Annual Savings / Migration Cost) × 100%
        Payback Period = Migration Cost / Annual Savings (years)
        5-Year NPV = (Annual Savings × 5) - Migration Cost
        """
        if migration_cost == 0:
            return {
                'roi_percentage': 0,
                'payback_years': 0,
                'npv_5year': 0
            }
        
        roi_percentage = (annual_savings / migration_cost) * 100
        payback_years = migration_cost / annual_savings if annual_savings > 0 else 0
        npv_5year = (annual_savings * 5) - migration_cost
        
        return {
            'roi_percentage': round(roi_percentage, 1),
            'payback_years': round(payback_years, 2),
            'npv_5year': round(npv_5year, 0)
        }
    
    def _save_dna_to_disk(self, project_dir: Path, dna_data: Dict) -> None:
        """Save Project DNA data to disk"""
        try:
            analysis_dir = project_dir / "analysis"
            if not analysis_dir.exists():
                analysis_dir.mkdir(parents=True, exist_ok=True)
            
            dna_file = analysis_dir / "project_dna.json"
            with open(dna_file, 'w') as f:
                json.dump(dna_data, f, indent=2)
            
            self.logger.info(f"Saved Project DNA to {dna_file}")
        except Exception as e:
            self.logger.warning(f"Could not save Project DNA to disk: {e}")
    
    def _get_empty_files_count(self) -> int:
        """
        Get count of empty/placeholder files from skipped programs.
        These are files that were discovered but contain no source code.
        """
        try:
            # This will be set during generate_project_dna call
            if hasattr(self, '_current_project_dir'):
                project_dir = self._current_project_dir
                
                # Count skipped programs (empty/placeholder files)
                skipped_count = 0
                for summary_dir in project_dir.glob("analysis/analysis/batch_*/summary"):
                    program_dir = summary_dir.parent
                    ir_dir = program_dir / "ir"
                    if not ir_dir.exists() or not list(ir_dir.glob("IR.json")):
                        # This program has a summary but no IR — check if it's skipped
                        for summary_file in summary_dir.glob("*_program_summary.json"):
                            try:
                                with open(summary_file, 'r') as f:
                                    summary_data = json.load(f)
                                if summary_data.get('status') == 'skipped':
                                    skipped_count += 1
                            except Exception:
                                pass
                
                return skipped_count
        except Exception as e:
            self.logger.warning(f"Could not get empty files count: {e}")
        
        return 0
    
    def _get_orphaned_paragraphs_count(self) -> int:
        """
        Get total count of orphaned paragraphs across all programs.
        Orphaned paragraphs are paragraphs that are never called.
        """
        try:
            if hasattr(self, '_current_project_dir'):
                project_dir = self._current_project_dir
                
                total_orphaned = 0
                
                # Scan all IR files for orphaned paragraphs
                for ir_file in project_dir.glob("analysis/analysis/batch_*/ir/IR.json"):
                    try:
                        with open(ir_file, 'r') as f:
                            ir_data = json.load(f)
                        
                        # Get orphaned paragraphs from metadata
                        metadata = ir_data.get('metadata', {})
                        orphaned_paragraphs = metadata.get('orphaned_paragraphs', [])
                        
                        total_orphaned += len(orphaned_paragraphs)
                        
                    except Exception as e:
                        self.logger.warning(f"Could not read IR file {ir_file}: {e}")
                        continue
                
                return total_orphaned
                
        except Exception as e:
            self.logger.warning(f"Could not get orphaned paragraphs count: {e}")
        
        return 0
    
    def _analyze_program_complexity(self, programs: List[Dict]) -> Dict[str, Any]:
        """
        Analyze portfolio complexity distribution and wave planning.
        Uses Equivalic Score for conversion optimization.
        """
        try:
            wave_plan = {
                "wave_1_automated": [],
                "wave_2_standard": [],
                "wave_3_complex": [],
                "wave_4_critical_risk": []
            }
            
            for program in programs:
                complexity_metrics = program.get('complexity_metrics', {})
                equivalic_data = complexity_metrics.get('equivalic', {})
                
                if not equivalic_data:
                    continue
                
                tshirt = equivalic_data.get('tshirt_size', 'STANDARD')
                
                program_entry = {
                    'name': program.get('program_name'),
                    'equivalic_score': equivalic_data.get('equivalic_score'),
                    'tshirt_size': tshirt,
                    'loc': program.get('lines_of_code', 0),
                    'execution_env': program.get('execution_environment'),
                    'conversion_risk': equivalic_data.get('conversion_risk', {}).get('risk_level'),
                    'estimated_effort_weeks': equivalic_data.get('estimated_effort', {}).get('adjusted_person_weeks'),
                }
                
                if tshirt == "AUTOMATED":
                    wave_plan["wave_1_automated"].append(program_entry)
                elif tshirt == "STANDARD":
                    wave_plan["wave_2_standard"].append(program_entry)
                elif tshirt == "COMPLEX":
                    wave_plan["wave_3_complex"].append(program_entry)
                else:  # CRITICAL_RISK
                    wave_plan["wave_4_critical_risk"].append(program_entry)
            
            # Calculate wave statistics
            return {
                "wave_plan": wave_plan,
                "wave_statistics": {
                    "wave_1": {
                        "count": len(wave_plan["wave_1_automated"]),
                        "total_loc": sum(p['loc'] for p in wave_plan["wave_1_automated"]),
                        "total_effort_weeks": sum(p['estimated_effort_weeks'] or 0 for p in wave_plan["wave_1_automated"]),
                        "automation": "100%"
                    },
                    "wave_2": {
                        "count": len(wave_plan["wave_2_standard"]),
                        "total_loc": sum(p['loc'] for p in wave_plan["wave_2_standard"]),
                        "total_effort_weeks": sum(p['estimated_effort_weeks'] or 0 for p in wave_plan["wave_2_standard"]),
                        "automation": "80%"
                    },
                    "wave_3": {
                        "count": len(wave_plan["wave_3_complex"]),
                        "total_loc": sum(p['loc'] for p in wave_plan["wave_3_complex"]),
                        "total_effort_weeks": sum(p['estimated_effort_weeks'] or 0 for p in wave_plan["wave_3_complex"]),
                        "automation": "50%"
                    },
                    "wave_4": {
                        "count": len(wave_plan["wave_4_critical_risk"]),
                        "total_loc": sum(p['loc'] for p in wave_plan["wave_4_critical_risk"]),
                        "total_effort_weeks": sum(p['estimated_effort_weeks'] or 0 for p in wave_plan["wave_4_critical_risk"]),
                        "automation": "20%"
                    }
                },
                "recommended_sequence": self._generate_wave_recommendations(wave_plan)
            }
        
        except Exception as e:
            self.logger.warning(f"Error analyzing program complexity: {e}")
            return {}
    
    def _generate_wave_recommendations(self, wave_plan: Dict[str, List[Dict]]) -> List[Dict[str, Any]]:
        """Generate recommendations for wave execution sequence"""
        recommendations = []
        
        # Wave 1: Automated (highest ROI, lowest risk)
        if wave_plan.get("wave_1_automated"):
            recommendations.append({
                "wave": 1,
                "name": "Automated Low-Hanging Fruit",
                "priority": "CRITICAL",
                "description": "100% automated, zero human intervention required",
                "estimated_duration": "1-2 weeks",
                "team_size": "1 DevOps engineer (monitoring only)",
                "success_probability": "95%+",
                "action": "Start immediately - maximum ROI"
            })
        
        # Wave 2: Standard (baseline volume)
        if wave_plan.get("wave_2_standard"):
            recommendations.append({
                "wave": 2,
                "name": "Standard Pipeline",
                "priority": "HIGH",
                "description": "Standard conversion pipeline with minimal human intervention",
                "estimated_duration": "3-4 weeks",
                "team_size": "2-3 standard conversion engineers",
                "success_probability": "85%",
                "action": "Run parallel with Wave 1"
            })
        
        # Wave 3: Complex (requires expertise)
        if wave_plan.get("wave_3_complex"):
            recommendations.append({
                "wave": 3,
                "name": "Complex Programs - Expert Handling",
                "priority": "MEDIUM",
                "description": "Requires senior engineers + LLM prompt engineering",
                "estimated_duration": "6-8 weeks",
                "team_size": "1-2 senior engineers + 1 LLM specialist",
                "success_probability": "70%",
                "action": "Start after Wave 1 achieves 80% completion"
            })
        
        # Wave 4: Critical Risk
        if wave_plan.get("wave_4_critical_risk"):
            recommendations.append({
                "wave": 4,
                "name": "Critical Risk - Manual Architecture Review",
                "priority": "LOWER (or eliminate)",
                "description": "Recommend manual rewrite for simplicity/reliability",
                "estimated_duration": "2-3 weeks per program",
                "team_size": "1 architect + 1 senior developer per program",
                "success_probability": "40-60% (LLM) vs 90%+ (manual)",
                "action": "Evaluate ROI: manual rewrite often FASTER than debugging LLM output"
            })
        
        return recommendations
