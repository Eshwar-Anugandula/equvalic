"""
Risk Assessment Service

Aggregates risk assessment data by delegating to ProjectDnaService
and enriching with classification and dependency health metrics.

Uses parallel execution for independent section computations and
process-based parallelism for CPU-bound per-program scoring at scale.
"""
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import json
import os
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed
from utils.system_logging import SystemLogger
from services.project_dna_service import ProjectDnaService

logger = SystemLogger("services.risk_assessment")

# Threshold: use ProcessPoolExecutor for per-program work above this count
_PARALLEL_PROGRAM_THRESHOLD = 50
# Max workers for section-level parallelism (I/O-bound)
_SECTION_WORKERS = min(7, (os.cpu_count() or 4) + 2)
# Max workers for program-level parallelism (CPU-bound)
_PROGRAM_WORKERS = min(os.cpu_count() or 4, 8)


# ── Module-level pure function for ProcessPoolExecutor (must be picklable) ──

def _extract_single_program_metrics(program: Dict) -> Dict[str, Any]:
    """Extract metrics from a single program dict. Pure function, no self."""
    complexity_metrics = program.get("complexity_metrics", {})
    equivalic = complexity_metrics.get("equivalic", {})

    raw_cyclomatic = None
    cc_data = complexity_metrics.get("cyclomatic", {})
    if isinstance(cc_data, dict):
        raw_cyclomatic = cc_data.get("raw_value", cc_data.get("value"))
    elif isinstance(cc_data, (int, float)):
        raw_cyclomatic = cc_data

    return {
        "program_name": program.get("program_name"),
        "lines_of_code": program.get("lines_of_code", 0),
        "complexity": program.get("complexity"),
        "cyclomatic_complexity": raw_cyclomatic,
        "execution_environment": program.get("execution_environment"),
        "data_access_pattern": program.get("data_access_pattern"),
        "sql_statement_count": program.get("sql_statement_count", 0),
        "file_operation_count": program.get("file_operation_count", 0),
        "dependency_count": program.get("dependencies", 0),
        "equivalic_score": equivalic.get("equivalic_score"),
        "tshirt_size": equivalic.get("tshirt_size"),
        "conversion_risk": equivalic.get("conversion_risk", {}).get("risk_level"),
        "estimated_effort_weeks": equivalic.get("estimated_effort", {}).get(
            "adjusted_person_weeks"
        ),
    }


class RiskAssessmentService:
    """Aggregates risk assessment data by delegating to ProjectDnaService
    and enriching with classification and dependency health.

    Parallelism strategy:
    - Section-level: ThreadPoolExecutor for 7 independent I/O-bound sections
    - Program-level: ProcessPoolExecutor for per-program metric extraction
      when portfolio exceeds _PARALLEL_PROGRAM_THRESHOLD
    """

    def __init__(self):
        self.dna_service = ProjectDnaService()
        self.logger = logger

    def generate_risk_assessment(
        self,
        project_id: str,
        project_dir: Path,
        raw_project_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Main entry point. Orchestrates all sub-methods in parallel
        and returns the full risk assessment response.
        """
        try:
            if not project_dir.exists():
                return {
                    "success": False,
                    "error": f"Project directory not found: {project_dir}",
                }

            self.dna_service._current_project_dir = project_dir

            # Load shared artifacts (sequential — needed by parallel sections)
            classification_report = self.dna_service._load_classification_report(
                project_dir
            )
            dependency_graph = self.dna_service._load_dependency_graph(project_dir)

            programs = self.dna_service._extract_programs_from_classification(
                classification_report, project_dir
            )

            if not programs:
                return {
                    "success": False,
                    "error": "No programs found in classification report",
                }

            project_name = (
                raw_project_name.split("_")[0]
                if raw_project_name
                else project_dir.name.split("_")[0]
            )

            # ── Parallel section computation ──
            # All 7 sections are independent — run them concurrently.
            section_results = self._compute_sections_parallel(
                programs, dependency_graph, project_dir
            )

            result = {
                "success": True,
                "project_id": project_id,
                "project_name": project_name,
                "generated_at": datetime.now().isoformat(),
                **section_results,
            }

            # Log section health for debugging
            for skey, sval in section_results.items():
                is_empty = (not sval) if not isinstance(sval, list) else (len(sval) == 0)
                self.logger.info(
                    f"  result['{skey}']: type={type(sval).__name__}, empty={is_empty}"
                )

            # Persist + load history (sequential — depends on result)
            self._persist_assessment(project_dir, result)
            result["assessment_history"] = self._load_assessment_history(project_dir)

            return result

        except Exception as e:
            self.logger.error(f"Error generating risk assessment: {e}")
            return {"success": False, "error": str(e)}

    # ──────────────────────────────────────────────────────────────
    # Parallel section orchestration
    # ──────────────────────────────────────────────────────────────

    def _compute_sections_parallel(
        self,
        programs: List[Dict],
        dependency_graph: Dict,
        project_dir: Path,
    ) -> Dict[str, Any]:
        """Run all 7 assessment sections in parallel using ThreadPoolExecutor.

        If any section fails during parallel execution, the entire batch is
        re-run sequentially so that one noisy section cannot silently blank
        out another section's results.
        """

        # Define section tasks: (result_key, callable)
        # Each callable takes no args (closures over shared data)
        tasks = {
            "risk_mitigation": lambda: self._get_risk_mitigation(
                programs, dependency_graph
            ),
            "modernization_readiness": lambda: self._get_modernization_readiness(
                programs, dependency_graph
            ),
            "migration_roadmap": lambda: self._get_migration_roadmap(programs),
            "complexity_analysis": lambda: self._get_complexity_analysis(programs),
            "classification_summary": lambda: self._get_classification_summary(
                project_dir
            ),
            "dependency_health": lambda: self._get_dependency_health(project_dir),
            "per_program_metrics": lambda: self._build_per_program_metrics(programs),
        }

        results: Dict[str, Any] = {}
        had_failure = False

        try:
            with ThreadPoolExecutor(
                max_workers=_SECTION_WORKERS, thread_name_prefix="risk_section"
            ) as executor:
                future_to_key = {
                    executor.submit(fn): key for key, fn in tasks.items()
                }

                for future in as_completed(future_to_key):
                    key = future_to_key[future]
                    try:
                        results[key] = future.result()
                        self.logger.info(
                            f"Section '{key}' completed (parallel). "
                            f"Type={type(results[key]).__name__}, "
                            f"empty={not results[key]}"
                        )
                    except Exception as e:
                        self.logger.warning(
                            f"Section '{key}' failed in parallel execution: {e}",
                            exc_info=True,
                        )
                        had_failure = True
                        results[key] = {} if key != "per_program_metrics" else []
        except Exception as e:
            self.logger.warning(
                f"ThreadPoolExecutor itself failed: {e}", exc_info=True
            )
            had_failure = True

        # ── Sequential fallback for any section that came back empty ──
        if had_failure:
            self.logger.info(
                "At least one section failed in parallel — "
                "re-running failed sections sequentially"
            )
            for key, fn in tasks.items():
                if not results.get(key):
                    try:
                        results[key] = fn()
                        self.logger.info(
                            f"Section '{key}' recovered via sequential fallback"
                        )
                    except Exception as e:
                        self.logger.error(
                            f"Section '{key}' also failed sequentially: {e}",
                            exc_info=True,
                        )
                        results[key] = {} if key != "per_program_metrics" else []

        return results


    # ──────────────────────────────────────────────────────────────
    # Section delegates (unchanged logic, wrapped for error handling)
    # ──────────────────────────────────────────────────────────────

    def _get_risk_mitigation(
        self, programs: List[Dict], dep_graph: Dict
    ) -> Dict[str, Any]:
        try:
            return self.dna_service._calculate_risk_mitigation(programs, dep_graph)
        except Exception as e:
            self.logger.warning(f"Error calculating risk mitigation: {e}")
            return {}

    def _get_modernization_readiness(
        self, programs: List[Dict], dep_graph: Dict
    ) -> Dict[str, Any]:
        try:
            return self.dna_service._calculate_modernization_readiness(
                programs, dep_graph
            )
        except Exception as e:
            self.logger.warning(f"Error calculating modernization readiness: {e}")
            return {}

    def _get_migration_roadmap(self, programs: List[Dict]) -> Dict[str, Any]:
        try:
            return self.dna_service._generate_migration_roadmap(programs)
        except Exception as e:
            self.logger.warning(f"Error generating migration roadmap: {e}")
            return {}

    def _get_complexity_analysis(self, programs: List[Dict]) -> Dict[str, Any]:
        try:
            result = self.dna_service._analyze_program_complexity(programs)
            if not result:
                self.logger.warning(
                    "complexity_analysis returned empty. "
                    f"programs_count={len(programs)}, "
                    f"programs_with_equivalic={sum(1 for p in programs if p.get('complexity_metrics', {}).get('equivalic'))}"
                )
            return result
        except Exception as e:
            self.logger.warning(f"Error analyzing program complexity: {e}", exc_info=True)
            return {}

    def _get_classification_summary(self, project_dir: Path) -> Dict[str, Any]:
        try:
            report_file = project_dir / "analysis" / "classification_report.json"
            if not report_file.exists():
                self.logger.warning(
                    f"classification_report.json not found at {report_file}"
                )
                return {}

            with open(report_file) as f:
                report = json.load(f)

            programs_by_env = report.get("programs_by_environment", {})
            all_programs = set()
            for prog_list in programs_by_env.values():
                all_programs.update(prog_list)

            execution_environment = {
                env: len(progs) for env, progs in programs_by_env.items()
            }
            programs_by_access = report.get("programs_by_data_access", {})
            data_access = {
                access: len(progs) for access, progs in programs_by_access.items()
            }
            programs_by_role = report.get("programs_by_functional_role", {})
            functional_role = {
                role: len(progs) for role, progs in programs_by_role.items()
            }

            result = {
                "total_programs": len(all_programs),
                "execution_environment": execution_environment,
                "data_access": data_access,
                "functional_role": functional_role,
                "hybrid_patterns": report.get("hybrid_patterns", {}),
                "programming_model": report.get("programming_model", {}),
            }

            self.logger.info(
                f"classification_summary: total_programs={len(all_programs)}, "
                f"env_keys={list(execution_environment.keys())}, "
                f"access_keys={list(data_access.keys())}, "
                f"role_keys={list(functional_role.keys())}"
            )

            return result

        except Exception as e:
            self.logger.warning(f"Error loading classification summary: {e}", exc_info=True)
            return {}

    def _get_dependency_health(self, project_dir: Path) -> Dict[str, Any]:
        try:
            dep_graph = self.dna_service._load_dependency_graph(project_dir)

            nodes = dep_graph.get("nodes", [])
            edges = dep_graph.get("edges", [])
            circular = dep_graph.get("circular_dependencies", [])
            semantic = dep_graph.get("semantic_validation", {})

            node_criticality = self._calculate_node_criticality(nodes, edges)
            weighted_circular = self._weight_circular_deps(circular, node_criticality)

            return {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "circular_dependencies": weighted_circular,
                "node_criticality": node_criticality,
                "semantic_validation": {
                    "validation_passed": semantic.get("validation_passed", True),
                    "copybook_consistency": semantic.get(
                        "copybook_consistency", {}
                    ),
                    "call_linkage_matching": semantic.get(
                        "call_linkage_matching", {}
                    ),
                    "errors": semantic.get("errors", []),
                    "warnings": semantic.get("warnings", []),
                },
            }

        except Exception as e:
            self.logger.warning(f"Error loading dependency health: {e}")
            return {}


    # ──────────────────────────────────────────────────────────────
    # Node criticality (parallelized for large graphs)
    # ──────────────────────────────────────────────────────────────

    def _calculate_node_criticality(
        self, nodes: List, edges: List
    ) -> Dict[str, Dict[str, Any]]:
        """Calculate business criticality per dependency graph node.

        For graphs with >500 nodes, uses ThreadPoolExecutor to parallelize
        the per-node scoring after the in-degree map is built.
        """
        # Build in-degree map (sequential — fast O(E) scan)
        in_degree: Dict[str, int] = {}
        for edge in edges:
            if isinstance(edge, dict):
                target = edge.get("target", edge.get("to", ""))
            else:
                target = str(edge)
            if target:
                in_degree[target] = in_degree.get(target, 0) + 1

        # Score each node
        if len(nodes) > 500:
            return self._score_nodes_parallel(nodes, in_degree)
        return self._score_nodes_sequential(nodes, in_degree)

    def _score_nodes_sequential(
        self, nodes: List, in_degree: Dict[str, int]
    ) -> Dict[str, Dict[str, Any]]:
        criticality: Dict[str, Dict[str, Any]] = {}
        for node in nodes:
            result = _score_single_node(node, in_degree)
            if result:
                criticality[result[0]] = result[1]
        return criticality

    def _score_nodes_parallel(
        self, nodes: List, in_degree: Dict[str, int]
    ) -> Dict[str, Dict[str, Any]]:
        criticality: Dict[str, Dict[str, Any]] = {}
        with ThreadPoolExecutor(
            max_workers=_SECTION_WORKERS, thread_name_prefix="node_crit"
        ) as executor:
            futures = [
                executor.submit(_score_single_node, node, in_degree)
                for node in nodes
            ]
            for future in as_completed(futures):
                try:
                    result = future.result()
                    if result:
                        criticality[result[0]] = result[1]
                except Exception:
                    pass
        return criticality

    def _weight_circular_deps(
        self,
        circular_deps: List,
        node_criticality: Dict[str, Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        weighted: List[Dict[str, Any]] = []
        for cycle in circular_deps:
            if isinstance(cycle, list):
                max_crit = 0.0
                max_level = "LOW"
                for node_name in cycle:
                    crit = node_criticality.get(str(node_name), {})
                    if crit.get("score", 0) > max_crit:
                        max_crit = crit.get("score", 0)
                        max_level = crit.get("level", "LOW")
                weighted.append({
                    "cycle": cycle,
                    "max_criticality_score": max_crit,
                    "severity": max_level,
                })
            else:
                weighted.append({
                    "cycle": [str(cycle)],
                    "max_criticality_score": 0,
                    "severity": "LOW",
                })

        weighted.sort(key=lambda x: x["max_criticality_score"], reverse=True)
        return weighted

    # ──────────────────────────────────────────────────────────────
    # Per-program metrics (ProcessPoolExecutor for large portfolios)
    # ──────────────────────────────────────────────────────────────

    def _build_per_program_metrics(
        self, programs: List[Dict]
    ) -> List[Dict[str, Any]]:
        """Flatten each program's Equivalic sub-fields to top-level keys.

        Uses ProcessPoolExecutor for true CPU parallelism when the portfolio
        exceeds _PARALLEL_PROGRAM_THRESHOLD programs. Below that threshold,
        the overhead of process spawning isn't worth it.
        """
        if len(programs) <= _PARALLEL_PROGRAM_THRESHOLD:
            return [_extract_single_program_metrics(p) for p in programs]

        self.logger.info(
            f"Parallel per-program extraction: {len(programs)} programs "
            f"across {_PROGRAM_WORKERS} processes"
        )

        metrics: List[Dict[str, Any]] = []
        with ProcessPoolExecutor(max_workers=_PROGRAM_WORKERS) as executor:
            # map() preserves order — important for consistent table rendering
            metrics = list(executor.map(
                _extract_single_program_metrics,
                programs,
                chunksize=max(1, len(programs) // (_PROGRAM_WORKERS * 4)),
            ))

        return metrics

    # ──────────────────────────────────────────────────────────────
    # Trending persistence
    # ──────────────────────────────────────────────────────────────

    def _persist_assessment(
        self, project_dir: Path, result: Dict[str, Any]
    ) -> None:
        try:
            history_dir = project_dir / "analysis" / "risk_assessment_history"
            history_dir.mkdir(parents=True, exist_ok=True)

            existing = sorted(history_dir.glob("assessment_*.json"), reverse=True)
            if existing:
                age = (
                    datetime.now()
                    - datetime.fromtimestamp(existing[0].stat().st_mtime)
                ).total_seconds()
                if age < 60:
                    return

            snapshot = {
                "timestamp": result.get("generated_at"),
                "quality_score": result.get("modernization_readiness", {}).get(
                    "quality_score"
                ),
                "risk_level": result.get("modernization_readiness", {}).get(
                    "risk_level"
                ),
                "readiness_status": result.get("modernization_readiness", {}).get(
                    "readiness_status"
                ),
                "total_programs": len(result.get("per_program_metrics", [])),
                "high_complexity_count": result.get("risk_mitigation", {}).get(
                    "high_complexity_count", 0
                ),
                "circular_deps_count": len(
                    result.get("dependency_health", {}).get(
                        "circular_dependencies", []
                    )
                ),
                "dead_code_pct": result.get("risk_mitigation", {}).get(
                    "dead_code_pct", 0
                ),
                "missing_dependencies": result.get("risk_mitigation", {}).get(
                    "missing_dependencies", 0
                ),
                "wave_statistics": result.get("complexity_analysis", {}).get(
                    "wave_statistics", {}
                ),
            }

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"assessment_{timestamp}.json"
            with open(history_dir / filename, "w") as f:
                json.dump(snapshot, f, indent=2)

        except Exception as e:
            self.logger.warning(f"Failed to persist assessment history: {e}")

    def _load_assessment_history(
        self, project_dir: Path
    ) -> List[Dict[str, Any]]:
        try:
            history_dir = project_dir / "analysis" / "risk_assessment_history"
            if not history_dir.exists():
                return []

            snapshots: List[Dict[str, Any]] = []
            for file in sorted(history_dir.glob("assessment_*.json")):
                try:
                    with open(file) as f:
                        snapshots.append(json.load(f))
                except Exception:
                    continue

            return snapshots

        except Exception as e:
            self.logger.warning(f"Failed to load assessment history: {e}")
            return []


# ── Module-level pure functions (picklable for ProcessPoolExecutor) ──


def _score_single_node(
    node: Any, in_degree: Dict[str, int]
) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Score a single dependency graph node. Pure function for parallel use."""
    if isinstance(node, dict):
        name = node.get("name", node.get("id", ""))
        node_type = str(node.get("type", "")).upper()
        env = str(
            node.get("execution_environment", node.get("environment", ""))
        ).upper()
    else:
        name = str(node)
        node_type = ""
        env = ""

    if not name:
        return None

    base = in_degree.get(name, 0)
    env_weight = 1.5 if "CICS" in env else 1.0

    type_weight = 1.0
    if node_type in ("MAIN", "DRIVER", "TRANSACTION"):
        type_weight = 1.5
    elif node_type in ("UTILITY", "HELPER", "COPYBOOK"):
        type_weight = 0.5

    score = round((1 + base) * env_weight * type_weight, 1)
    if score >= 5:
        level = "HIGH"
    elif score >= 2:
        level = "MEDIUM"
    else:
        level = "LOW"

    return (
        name,
        {
            "score": score,
            "level": level,
            "in_degree": base,
            "environment": env or "UNKNOWN",
        },
    )
