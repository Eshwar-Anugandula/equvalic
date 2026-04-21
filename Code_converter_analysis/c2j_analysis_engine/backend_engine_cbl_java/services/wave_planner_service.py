"""
Wave Planner Service

Computes dependency-aware conversion waves from the project dependency graph
and Equivalic complexity scores. Uses Tarjan's SCC algorithm for cycle detection,
BFS-based dependency layering, and T-shirt size sub-grouping within layers.

Persists wave_plan.json to {project_dir}/analysis/wave_plan.json with
filelock-protected read-modify-write for concurrent access safety.
"""
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple, Callable
import json
import os
from datetime import datetime

import filelock

from shared.file_lock import locked_file_operation, FileLockTimeoutError
from shared.platform_config import PlatformConfig
from shared.wave_plan_contract import wave_plan_program_contract

from utils.system_logging import SystemLogger
from services.project_dna_service import ProjectDnaService

logger = SystemLogger("services.wave_planner")

# T-shirt size ordering for sub-wave grouping (lower = earlier wave)
_TSHIRT_ORDER = {
    "AUTOMATED": 0,
    "STANDARD": 1,
    "COMPLEX": 2,
    "CRITICAL_RISK": 3,
}

# Default effort (person-weeks) per T-shirt size when IR data is missing
_DEFAULT_EFFORT_WEEKS = {
    "AUTOMATED": 0.1,
    "STANDARD": 0.5,
    "COMPLEX": 2.0,
    "CRITICAL_RISK": 4.0,
}

# Valid conversion statuses
_VALID_STATUSES = {"NOT_STARTED", "IN_FLIGHT", "CONVERTED", "BLOCKED", "DEFERRED"}


class WavePlannerService:
    """
    Computes dependency-aware conversion waves, tracks program status,
    and provides dashboard metrics for the conversion planning UI.

    Wave computation algorithm:
    1. Build adjacency list from dependency graph edges (caller → callee)
    2. Find SCCs using Tarjan's algorithm (handles circular dependencies)
    3. Build condensation DAG and compute dependency layers via BFS
    4. Within each layer, sub-group by T-shirt size
    5. Exclude DEFERRED programs; slice oversized sub-waves by capacity
    6. Compute metrics per wave (effort, LLM cost, testing, risk)
    """

    def __init__(self):
        self.logger = logger
        self.dna_service = ProjectDnaService()

        # LLM cost engine baseline config
        self.testing_ratio: float = 0.4
        self.cost_per_1k_input_tokens: float = 0.03
        self.cost_per_1k_output_tokens: float = 0.06
        self.tokens_per_loc: int = 4
        self.max_programs_per_wave: int = 20
        self.max_loc_per_wave: int = 5000
        # Optional operational grouping mode (JCL/CICS/business-unit aware).
        # Backward-compatible: legacy behavior stays active when no manifest exists.
        self.enable_operational_grouping: bool = (
            str(os.getenv("WAVE_PLANNER_ENABLE_OPERATIONAL_GROUPS", "true")).strip().lower()
            in {"1", "true", "yes", "on"}
        )
        # Strict mode: one JCL job group maps to one primary wave.
        self.strict_job_waves: bool = (
            str(os.getenv("WAVE_PLANNER_STRICT_JOB_WAVES", "true")).strip().lower()
            in {"1", "true", "yes", "on"}
        )


    # ── Wave Computation ──────────────────────────────────────────────────────

    def generate_wave_plan(
        self, project_id: str, project_dir: Path
    ) -> Dict[str, Any]:
        """
        Main entry point. Loads dependency graph + Equivalic scores,
        computes dependency-aware waves, persists wave_plan.json.

        Returns:
            {"success": bool, "wave_plan": {...}, "error": str (if failed)}
        """
        try:
            project_dir = Path(project_dir)

            # Load dependency graph
            dep_graph = self.dna_service._load_dependency_graph(project_dir)
            if not dep_graph.get("nodes"):
                return {
                    "success": False,
                    "error": "Dependency graph not found. Run analysis pipeline first.",
                }

            # ISSUE-13: DB2 / SQL symbols appear as edge targets only — tag them so UI/planner
            # can filter "programs" vs tables.
            sql_edge_targets = self._edge_sql_reference_targets(dep_graph)

            # Load per-program Equivalic metrics
            program_metrics = self._load_program_metrics(project_dir)

            # Build adjacency (forward: caller→callee, reverse: callee→caller)
            forward_adj, reverse_adj = self._build_adjacency_from_graph(dep_graph)

            # Ensure every node in the dependency graph has a metrics entry.
            # IR-based loading only captures COBOL programs; JCL scripts and
            # copybooks appear in the graph but lack IR files.
            #
            # Nodes that appear in the graph but have NO IR files are external
            # references (utilities, copybook-defined structures, etc.).  They
            # should NOT be treated as convertible BATCH programs.
            analysis_dir = project_dir / "analysis" / "analysis"
            for node in dep_graph.get("nodes", []):
                name = node.get("id") or node.get("name") or node.get("program_name", "")
                if not name or name in program_metrics:
                    continue
                node_type = (node.get("type") or "program").upper()

                # Determine execution_env from node type first
                if node_type in ("JCL", "JOB"):
                    exec_env = "JCL"
                    node_kind = "JCL"
                elif node_type in ("COPYBOOK", "COPY"):
                    exec_env = "COPYBOOK"
                    node_kind = "COPYBOOK"
                else:
                    # For generic "PROGRAM" nodes, check if analysis artifacts
                    # actually exist on disk.  If not, this is an external
                    # reference (system utility, unresolved call target, etc.)
                    # and should not be placed in a convertible wave.
                    has_artifacts = False
                    if analysis_dir.exists():
                        for prefix in ("batch_", "online_", ""):
                            candidate = analysis_dir / f"{prefix}{name}"
                            if candidate.is_dir() and (candidate / "ir").exists():
                                has_artifacts = True
                                break
                    if name in sql_edge_targets and not has_artifacts:
                        exec_env = "SQL_REFERENCE"
                        node_kind = "SQL_TABLE"
                    else:
                        exec_env = "BATCH" if has_artifacts else "UTILITY"
                        node_kind = (
                            "COBOL_PROGRAM" if exec_env == "BATCH" else "EXTERNAL_REFERENCE"
                        )

                program_metrics[name] = {
                    "name": name,
                    "equivalic_score": 0.0,
                    "tshirt_size": "AUTOMATED" if exec_env != "BATCH" else "STANDARD",
                    "loc": node.get("loc", 0) or node.get("lines_of_code", 0) or 0,
                    "execution_env": exec_env,
                    "conversion_risk": "LOW" if exec_env != "BATCH" else "MEDIUM",
                    "estimated_effort_weeks": 0.1 if exec_env != "BATCH" else 1.0,
                    "token_multiplier": 1.0,
                    "node_type": node_type,
                    "node_kind": node_kind,
                    "dependencies": [],
                    "dependents": [],
                }

            # Edge-only targets: programs that appear as edge targets in the
            # dependency graph but are NOT listed as nodes (e.g. CICS LINK
            # targets, unresolved CALL targets).  Without this, they end up
            # in the adjacency graph → dependency layers → waves with no
            # metrics entry, causing them to be treated as convertible BATCH
            # programs with default values.
            all_adj_programs = set(forward_adj.keys()) | set(reverse_adj.keys())
            for name in all_adj_programs:
                if name in program_metrics:
                    continue
                # Same artifact-checking logic as the node loop above.
                has_artifacts = False
                if analysis_dir.exists():
                    for prefix in ("batch_", "online_", ""):
                        candidate = analysis_dir / f"{prefix}{name}"
                        if candidate.is_dir() and (candidate / "ir").exists():
                            has_artifacts = True
                            break
                if name in sql_edge_targets and not has_artifacts:
                    exec_env = "SQL_REFERENCE"
                    node_kind = "SQL_TABLE"
                else:
                    exec_env = "BATCH" if has_artifacts else "UTILITY"
                    node_kind = (
                        "COBOL_PROGRAM" if exec_env == "BATCH" else "EXTERNAL_REFERENCE"
                    )
                program_metrics[name] = {
                    "name": name,
                    "equivalic_score": 0.0,
                    "tshirt_size": "AUTOMATED" if exec_env != "BATCH" else "STANDARD",
                    "loc": 0,
                    "execution_env": exec_env,
                    "conversion_risk": "LOW" if exec_env != "BATCH" else "MEDIUM",
                    "estimated_effort_weeks": 0.1 if exec_env != "BATCH" else 1.0,
                    "token_multiplier": 1.0,
                    "node_type": "PROGRAM",
                    "node_kind": node_kind,
                    "dependencies": [],
                    "dependents": [],
                }

            def _has_ir_artifacts(pname: str) -> bool:
                if not analysis_dir.exists():
                    return False
                for prefix in ("batch_", "online_", ""):
                    candidate = analysis_dir / f"{prefix}{pname}"
                    if candidate.is_dir() and (candidate / "ir").exists():
                        return True
                return False

            # Reconcile: table symbols can appear in classification as BATCH stubs — force SQL_REFERENCE
            for pname in list(program_metrics.keys()):
                if pname not in sql_edge_targets:
                    continue
                if _has_ir_artifacts(pname):
                    continue
                pm = program_metrics[pname]
                pm["execution_env"] = "SQL_REFERENCE"
                pm["node_kind"] = "SQL_TABLE"
                pm["tshirt_size"] = "AUTOMATED"
                pm["conversion_risk"] = "LOW"
                pm["estimated_effort_weeks"] = min(pm.get("estimated_effort_weeks", 0.1), 0.1)

            # Inject dependency/dependent lists into program_metrics so they
            # persist into wave_plan.json and are available for constraint
            # validation, auto-unblock, and the frontend detail panel.
            for prog, m in program_metrics.items():
                m["dependencies"] = forward_adj.get(prog, [])
                m["dependents"] = reverse_adj.get(prog, [])

            # Find SCCs (handles circular dependencies)
            sccs = self._find_sccs(forward_adj)

            # Compute dependency layers via BFS on condensation DAG
            layers = self._compute_dependency_layers(forward_adj, sccs)

            # Optional: load operational grouping manifest (JCL/CICS/business units).
            operational_groups = self._load_operational_groups(project_dir)

            # Initialize all programs to NOT_STARTED
            all_program_names = list(program_metrics.keys())
            conversion_statuses = {
                name: {
                    "status": "NOT_STARTED",
                    "updated_at": datetime.utcnow().isoformat() + "Z",
                    "blocked_reason": None,
                    "history": [
                        {
                            "status": "NOT_STARTED",
                            "timestamp": datetime.utcnow().isoformat() + "Z",
                            "action": "initial",
                        }
                    ],
                }
                for name in all_program_names
            }

            # Assign programs to waves
            waves = self._assign_waves(
                layers,
                program_metrics,
                conversion_statuses,
                operational_groups=operational_groups,
            )

            # Delivery Preview overlay for wave-planning UI:
            # per-wave JCL/CICS bundle context + dependency graph slice.
            self._attach_delivery_preview(
                waves=waves,
                forward_adj=forward_adj,
                reverse_adj=reverse_adj,
                program_metrics=program_metrics,
                operational_groups=operational_groups,
                project_dir=project_dir,
            )

            # Compute metrics for each wave
            for wave in waves:
                wave["metrics"] = self._compute_wave_metrics(wave, program_metrics)

            # Stub: strangler fig bridges (full impl in Task 2)
            strangler_fig_bridges = self._compute_strangler_fig_bridges(
                forward_adj, reverse_adj, conversion_statuses, waves
            )

            total_loc = sum(
                m.get("loc", 0) for m in program_metrics.values()
            )
            projected_total_cost = sum(
                w["metrics"].get("llm_cost_estimate", 0.0) for w in waves
            )

            convertible_count = sum(
                1
                for w in waves
                if w.get("convertible", True)
                for p in w.get("programs", [])
                if p.get("requires_ir")
            )
            reference_count = sum(
                1
                for w in waves
                for p in w.get("programs", [])
                if not p.get("requires_ir", True)
            )

            plan: Dict[str, Any] = {
                "metadata": {
                    "project_id": project_id,
                    "generated_at": datetime.utcnow().isoformat() + "Z",
                    "algorithm_version": "1.0",
                    "total_programs": len(all_program_names),
                    "convertible_cobol_program_count": convertible_count,
                    "reference_node_count": reference_count,
                    "total_waves": len(waves),
                    "operational_grouping_enabled": bool(
                        self.enable_operational_grouping and operational_groups.get("groups")
                    ),
                    "operational_group_count": len(operational_groups.get("groups", [])),
                    "config": {
                        "testing_ratio": self.testing_ratio,
                        "cost_per_1k_input_tokens": self.cost_per_1k_input_tokens,
                        "cost_per_1k_output_tokens": self.cost_per_1k_output_tokens,
                        "tokens_per_loc": self.tokens_per_loc,
                    },
                },
                "waves": waves,
                "operational_groups": {
                    "source": operational_groups.get("source"),
                    "groups": operational_groups.get("groups", []),
                },
                "program_context_links": self._build_program_context_links(
                    all_program_names=all_program_names,
                    operational_groups=operational_groups,
                ),
                "strangler_fig_bridges": strangler_fig_bridges,
                "conversion_statuses": conversion_statuses,
                "edit_history": [],
                "dashboard_snapshot": {
                    "programs_converted_pct": 0,
                    "loc_converted_pct": 0,
                    "cost_to_date": 0,
                    "projected_total_cost": round(projected_total_cost, 2),
                    "projected_completion_date": None,
                    "current_wave": None,
                    "weekly_snapshots": [],
                },
            }

            self._save_wave_plan(project_dir, plan)
            self.logger.info(
                f"Wave plan generated: {len(waves)} waves, "
                f"{len(all_program_names)} programs, project={project_id}"
            )
            return {"success": True, "wave_plan": plan}

        except Exception as e:
            self.logger.error(f"Error generating wave plan: {e}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _build_program_context_links(
        self,
        *,
        all_program_names: List[str],
        operational_groups: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Build many-to-many linkage maps:
          - program_to_groups
          - group_to_programs
        """
        program_to_groups: Dict[str, List[str]] = {p: [] for p in all_program_names}
        group_to_programs: Dict[str, Dict[str, Any]] = {}
        groups = operational_groups.get("groups", []) if operational_groups else []

        for raw in groups:
            if not isinstance(raw, dict):
                continue
            gid = str(raw.get("group_id") or raw.get("id") or "").strip()
            if not gid:
                continue
            members_raw = raw.get("members", [])
            members: List[str] = []
            for m in members_raw if isinstance(members_raw, list) else []:
                if isinstance(m, str):
                    name = m.strip()
                elif isinstance(m, dict):
                    name = str(m.get("name") or m.get("id") or "").strip()
                else:
                    name = ""
                if not name:
                    continue
                members.append(name)
                if name in program_to_groups and gid not in program_to_groups[name]:
                    program_to_groups[name].append(gid)

            group_to_programs[gid] = {
                "group_type": str(raw.get("group_type") or raw.get("type") or "OPERATIONAL").upper(),
                "members": sorted(set(members)),
            }

        for p in program_to_groups:
            program_to_groups[p] = sorted(program_to_groups[p])

        return {
            "program_to_groups": program_to_groups,
            "group_to_programs": group_to_programs,
        }

    def _load_cics_program_to_transactions(self, project_dir: Path) -> Dict[str, List[str]]:
        """
        Build mapping: program_name -> [transaction ids]
        from analysis/unified/cics_resources.json (if present).
        """
        cics_path = project_dir / "analysis" / "unified" / "cics_resources.json"
        if not cics_path.exists():
            return {}
        try:
            with open(cics_path, "r", encoding="utf-8") as f:
                payload = json.load(f) or {}
            out: Dict[str, List[str]] = {}
            for tx in payload.get("transactions", []) or []:
                if not isinstance(tx, dict):
                    continue
                program = str(tx.get("program") or "").strip()
                txid = str(tx.get("name") or tx.get("transaction_id") or "").strip()
                if not program or not txid:
                    continue
                out.setdefault(program, [])
                if txid not in out[program]:
                    out[program].append(txid)
            return out
        except Exception as e:
            self.logger.warning(f"Failed reading cics_resources.json for delivery preview: {e}")
            return {}

    def _attach_delivery_preview(
        self,
        *,
        waves: List[Dict[str, Any]],
        forward_adj: Dict[str, List[str]],
        reverse_adj: Dict[str, List[str]],
        program_metrics: Dict[str, Dict[str, Any]],
        operational_groups: Dict[str, Any],
        project_dir: Path,
    ) -> None:
        """
        Enrich each wave with delivery-preview data used by wave planning UI:
        - JCL bundles in the wave
        - CICS bundles in the wave
        - wave-local dependency graph + cross-wave dependencies
        """
        program_to_groups: Dict[str, List[Dict[str, Any]]] = {}
        groups = operational_groups.get("groups", []) if operational_groups else []
        for raw in groups:
            if not isinstance(raw, dict):
                continue
            group_id = str(raw.get("group_id") or raw.get("id") or "").strip()
            if not group_id:
                continue
            group_type = str(raw.get("group_type") or raw.get("type") or "OPERATIONAL").upper()
            members = raw.get("members", []) if isinstance(raw.get("members", []), list) else []
            for m in members:
                if isinstance(m, str):
                    name = m.strip()
                elif isinstance(m, dict):
                    name = str(m.get("name") or m.get("id") or "").strip()
                else:
                    name = ""
                if not name:
                    continue
                program_to_groups.setdefault(name, []).append(
                    {
                        "group_id": group_id,
                        "group_type": group_type,
                        "must_be_atomic": bool(raw.get("must_be_atomic", True)),
                    }
                )

        cics_tx_by_program = self._load_cics_program_to_transactions(project_dir)

        for wave in waves:
            programs = wave.get("programs", []) or []
            names = [str(p.get("name") or p.get("program_name") or "").strip() for p in programs]
            names = [n for n in names if n]
            name_set = set(names)

            # Bundle discovery: manifest-first, then environment fallback.
            jcl_bundles: Dict[str, Dict[str, Any]] = {}
            cics_bundles: Dict[str, Dict[str, Any]] = {}
            standalone_jcl: List[str] = []
            standalone_cics: List[str] = []

            for n in names:
                contexts = program_to_groups.get(n, [])
                env = str(program_metrics.get(n, {}).get("execution_env", "BATCH")).upper()

                jcl_contexts = [c for c in contexts if c.get("group_type") == "JCL_JOB"]
                if jcl_contexts:
                    for g in jcl_contexts:
                        entry = jcl_bundles.setdefault(
                            g["group_id"],
                            {
                                "bundle_id": g["group_id"],
                                "bundle_type": "JCL_JOB",
                                "atomic": bool(g.get("must_be_atomic", True)),
                                "members": [],
                                "direct_members": [],
                                "shared_members": [],
                                "shared_with": {},
                            },
                        )
                        if n not in entry["members"]:
                            entry["members"].append(n)
                        if len(jcl_contexts) > 1:
                            if n not in entry["shared_members"]:
                                entry["shared_members"].append(n)
                            others = sorted(
                                {
                                    c.get("group_id")
                                    for c in jcl_contexts
                                    if c.get("group_id") != g["group_id"]
                                }
                            )
                            entry["shared_with"][n] = others
                        else:
                            if n not in entry["direct_members"]:
                                entry["direct_members"].append(n)
                elif env == "JCL":
                    standalone_jcl.append(n)

                cics_contexts = [
                    c for c in contexts
                    if c.get("group_type") in {"CICS_BUNDLE", "CICS_TRANSACTION", "CICS"}
                ]
                if cics_contexts:
                    for g in cics_contexts:
                        entry = cics_bundles.setdefault(
                            g["group_id"],
                            {
                                "bundle_id": g["group_id"],
                                "bundle_type": g["group_type"],
                                "atomic": bool(g.get("must_be_atomic", True)),
                                "members": [],
                                "direct_members": [],
                                "shared_members": [],
                                "shared_with": {},
                                "transactions": [],
                            },
                        )
                        if n not in entry["members"]:
                            entry["members"].append(n)
                        for tx in cics_tx_by_program.get(n, []):
                            if tx not in entry["transactions"]:
                                entry["transactions"].append(tx)
                        if len(cics_contexts) > 1:
                            if n not in entry["shared_members"]:
                                entry["shared_members"].append(n)
                            others = sorted(
                                {
                                    c.get("group_id")
                                    for c in cics_contexts
                                    if c.get("group_id") != g["group_id"]
                                }
                            )
                            entry["shared_with"][n] = others
                        else:
                            if n not in entry["direct_members"]:
                                entry["direct_members"].append(n)
                elif env in {"CICS", "ONLINE"} and cics_tx_by_program.get(n):
                    standalone_cics.append(n)

            # Add fallback bundle entries for ungrouped JCL/CICS names.
            for n in sorted(set(standalone_jcl)):
                bundle_id = f"JCL::{n}"
                jcl_bundles.setdefault(
                    bundle_id,
                    {
                        "bundle_id": bundle_id,
                        "bundle_type": "JCL_JOB",
                        "atomic": False,
                        "members": [n],
                        "direct_members": [n],
                        "shared_members": [],
                        "shared_with": {},
                    },
                )
            for n in sorted(set(standalone_cics)):
                bundle_id = f"CICS::{n}"
                cics_bundles.setdefault(
                    bundle_id,
                    {
                        "bundle_id": bundle_id,
                        "bundle_type": "CICS_BUNDLE",
                        "atomic": False,
                        "members": [n],
                        "direct_members": [n],
                        "shared_members": [],
                        "shared_with": {},
                        "transactions": sorted(set(cics_tx_by_program.get(n, []))),
                    },
                )

            # Wave-scoped dependency graph.
            local_edges: List[Dict[str, str]] = []
            upstream: List[Dict[str, str]] = []
            downstream: List[Dict[str, str]] = []
            for src in names:
                for dst in forward_adj.get(src, []):
                    edge = {"from": src, "to": dst}
                    if dst in name_set:
                        local_edges.append(edge)
                    else:
                        upstream.append(edge)
                # Capture reverse-only edges where upstream caller is outside wave.
                for caller in reverse_adj.get(src, []):
                    if caller not in name_set:
                        downstream.append({"from": caller, "to": src})

            wave["delivery_preview"] = {
                "jcl_bundles": sorted(
                    jcl_bundles.values(), key=lambda b: (b.get("bundle_id", ""))
                ),
                "cics_bundles": sorted(
                    cics_bundles.values(), key=lambda b: (b.get("bundle_id", ""))
                ),
                "dependency_graph": {
                    "nodes": names,
                    "edges": local_edges,
                    "incoming_from_other_waves": sorted(
                        {json.dumps(e, sort_keys=True) for e in downstream}
                    ),
                    "outgoing_to_other_waves": sorted(
                        {json.dumps(e, sort_keys=True) for e in upstream}
                    ),
                },
            }

            # Convert serialized edge sets back to objects for UI consumption.
            wave["delivery_preview"]["dependency_graph"]["incoming_from_other_waves"] = [
                json.loads(s)
                for s in wave["delivery_preview"]["dependency_graph"]["incoming_from_other_waves"]
            ]
            wave["delivery_preview"]["dependency_graph"]["outgoing_to_other_waves"] = [
                json.loads(s)
                for s in wave["delivery_preview"]["dependency_graph"]["outgoing_to_other_waves"]
            ]

    def _load_operational_groups(self, project_dir: Path) -> Dict[str, Any]:
        """
        Optional operational grouping manifest for wave assignment.

        Preferred path:
          - analysis/unified/operational_groups.json
        Fallback path:
          - analysis/operational_groups.json

        Expected shape:
          {
            "groups": [
              {
                "group_id": "job_A",
                "group_type": "JCL_JOB",
                "must_be_atomic": true,
                "priority": 100,
                "members": ["PROGA", {"name": "PROGB"}]
              }
            ]
          }
        """
        candidates = [
            project_dir / "analysis" / "unified" / "operational_groups.json",
            project_dir / "analysis" / "operational_groups.json",
        ]
        for path in candidates:
            if not path.exists():
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    payload = json.load(f) or {}
                groups = payload.get("groups")
                if not isinstance(groups, list):
                    self.logger.warning(
                        f"Operational grouping manifest present but invalid groups list: {path}"
                    )
                    return {"source": str(path), "groups": []}
                self.logger.info(
                    f"Loaded operational grouping manifest: {path} (groups={len(groups)})"
                )
                return {"source": str(path), "groups": groups}
            except Exception as e:
                self.logger.warning(
                    f"Failed reading operational grouping manifest {path}: {e}"
                )
                return {"source": str(path), "groups": []}
        # Fallback: infer groups from analysis artifacts when no manifest exists.
        inferred = self._infer_operational_groups(project_dir)
        if inferred:
            self.logger.info(
                f"Inferred operational groups from artifacts: groups={len(inferred)}"
            )
            return {"source": "inferred_from_artifacts", "groups": inferred}
        return {"source": None, "groups": []}

    def _infer_operational_groups(self, project_dir: Path) -> List[Dict[str, Any]]:
        """
        Best-effort operational grouping inference.

        Sources:
          - analysis/classification_report.json (batch_jobs)
          - analysis/analysis/batch_*/jcl_metadata.json (programs_called)
          - analysis/unified/cics_resources.json (transactions)
        """
        groups: List[Dict[str, Any]] = []
        seen_ids: set = set()
        analysis_dir = project_dir / "analysis"
        unified_dir = analysis_dir / "unified"
        nested_analysis_dir = analysis_dir / "analysis"

        def _add_group(group: Dict[str, Any]) -> None:
            gid = str(group.get("group_id") or "").strip()
            members = group.get("members") or []
            if not gid or not members or gid in seen_ids:
                return
            seen_ids.add(gid)
            # Normalize members to string IDs.
            norm_members = []
            for m in members:
                if isinstance(m, str) and m.strip():
                    norm_members.append(m.strip())
                elif isinstance(m, dict):
                    name = str(m.get("name") or m.get("id") or "").strip()
                    if name:
                        norm_members.append(name)
            if not norm_members:
                return
            group["members"] = sorted(set(norm_members))
            groups.append(group)

        # 1) JCL groups from classification report
        classification_path = analysis_dir / "classification_report.json"
        if classification_path.exists():
            try:
                with open(classification_path, "r", encoding="utf-8") as f:
                    classification = json.load(f) or {}
                batch_jobs = (
                    (classification.get("control_flow_patterns") or {}).get("batch_jobs") or []
                )
                for bj in batch_jobs:
                    if not isinstance(bj, dict):
                        continue
                    job = str(bj.get("job_name") or bj.get("jcl_job_name") or "").strip()
                    program = str(bj.get("program") or "").strip()
                    if not job:
                        continue
                    members = [job]
                    if program:
                        members.append(program)
                    _add_group(
                        {
                            "group_id": f"JCL::{job}",
                            "group_type": "JCL_JOB",
                            "must_be_atomic": True,
                            "priority": 100,
                            "members": members,
                        }
                    )
            except Exception as e:
                self.logger.warning(f"Failed inferring JCL groups from classification_report: {e}")

        # 2) JCL groups from per-job metadata folders
        if nested_analysis_dir.exists():
            try:
                for batch_dir in nested_analysis_dir.glob("batch_*/jcl_metadata.json"):
                    try:
                        with open(batch_dir, "r", encoding="utf-8") as f:
                            meta = json.load(f) or {}
                        job_name = str(
                            meta.get("job_name")
                            or meta.get("jcl_job_name")
                            or batch_dir.parent.name.replace("batch_", "")
                        ).strip()
                        programs_called = meta.get("programs_called") or []
                        extracted_programs: List[str] = []
                        for p in programs_called:
                            if isinstance(p, str):
                                name = p.strip()
                            elif isinstance(p, dict):
                                name = str(
                                    p.get("program")
                                    or p.get("name")
                                    or p.get("id")
                                    or ""
                                ).strip()
                            else:
                                name = ""
                            if name:
                                extracted_programs.append(name)
                        members = [job_name] + extracted_programs
                        _add_group(
                            {
                                "group_id": f"JCL::{job_name}",
                                "group_type": "JCL_JOB",
                                "must_be_atomic": True,
                                "priority": 100,
                                "members": members,
                            }
                        )
                    except Exception:
                        continue
            except Exception as e:
                self.logger.warning(f"Failed scanning jcl_metadata for inferred groups: {e}")

        # 3) CICS bundles from cics_resources transactions
        cics_path = unified_dir / "cics_resources.json"
        if cics_path.exists():
            try:
                with open(cics_path, "r", encoding="utf-8") as f:
                    cics = json.load(f) or {}
                for tx in cics.get("transactions", []) or []:
                    if not isinstance(tx, dict):
                        continue
                    txid = str(tx.get("name") or tx.get("transaction_id") or "").strip()
                    program = str(tx.get("program") or "").strip()
                    if not txid and not program:
                        continue
                    gid = f"CICS::{txid or program}"
                    members = [m for m in [program] if m]
                    if not members:
                        continue
                    _add_group(
                        {
                            "group_id": gid,
                            "group_type": "CICS_BUNDLE",
                            "must_be_atomic": True,
                            "priority": 200,
                            "members": members,
                        }
                    )
            except Exception as e:
                self.logger.warning(f"Failed inferring CICS groups from cics_resources: {e}")

        # 4) Normalize inferred JCL groups:
        # If a singleton JCL group (e.g., JCL::ORDVAL) is fully contained inside a
        # larger JCL job bundle (e.g., JCL::EXECUTE with ORDVAL/ORDINV/...),
        # drop the singleton so one JCL job maps to one primary wave milestone.
        groups = self._normalize_inferred_jcl_groups(groups)
        return groups

    def _normalize_inferred_jcl_groups(self, groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Collapse overlapping inferred JCL groups to favor full job bundles."""
        if not groups:
            return groups

        jcl_groups = [
            g for g in groups
            if str(g.get("group_type") or "").upper() == "JCL_JOB"
            and isinstance(g.get("members"), list)
        ]
        if len(jcl_groups) < 2:
            return groups

        # Prefer larger bundles as canonical JCL job groups.
        keep_ids: set = set()
        drop_ids: set = set()
        sorted_jcl = sorted(
            jcl_groups,
            key=lambda g: (len(set(g.get("members") or [])), str(g.get("group_id") or "")),
            reverse=True,
        )

        for i, g in enumerate(sorted_jcl):
            gid = str(g.get("group_id") or "")
            g_members = set(str(m).strip() for m in (g.get("members") or []) if str(m).strip())
            if not gid or not g_members:
                continue
            keep_ids.add(gid)

            for other in sorted_jcl[i + 1:]:
                oid = str(other.get("group_id") or "")
                if not oid or oid in drop_ids:
                    continue
                o_members = set(
                    str(m).strip() for m in (other.get("members") or [])
                    if str(m).strip()
                )
                if not o_members:
                    continue
                # Drop strict subset singleton/partial inferred groups.
                if o_members.issubset(g_members):
                    # Keep exact duplicates with same cardinality only once by gid order.
                    if o_members == g_members:
                        if oid > gid:
                            drop_ids.add(oid)
                    else:
                        drop_ids.add(oid)

        if not drop_ids:
            return groups

        normalized = [g for g in groups if str(g.get("group_id") or "") not in drop_ids]
        self.logger.info(
            f"Normalized inferred JCL groups: dropped {len(drop_ids)} subset group(s): {sorted(drop_ids)}"
        )
        return normalized


    def _load_program_metrics(
        self, project_dir: Path
    ) -> Dict[str, Dict[str, Any]]:
        """
        Load per-program Equivalic data from classification report + IR metadata.
        Returns dict keyed by program name.
        """
        metrics: Dict[str, Dict[str, Any]] = {}

        try:
            report_file = project_dir / "analysis" / "classification_report.json"
            if not report_file.exists():
                # Try nested path
                report_file = project_dir / "analysis" / "analysis" / "classification_report.json"

            if report_file.exists():
                with open(report_file) as f:
                    report = json.load(f)
            else:
                self.logger.warning(f"classification_report.json not found at {project_dir}")
                report = {}

            # Collect all program names from classification report
            programs_by_env = report.get("programs_by_environment", {})
            all_program_names: set = set()
            for prog_list in programs_by_env.values():
                all_program_names.update(prog_list)

            # Load IR files for detailed Equivalic data
            analysis_dir = project_dir / "analysis" / "analysis"
            if analysis_dir.exists():
                for prog_dir in analysis_dir.iterdir():
                    if not prog_dir.is_dir():
                        continue
                    # Support both batch_ and online_ prefixes
                    program_name = prog_dir.name
                    for prefix in ("batch_", "online_", ""):
                        if program_name.startswith(prefix) and prefix:
                            program_name = program_name[len(prefix):]
                            break

                    ir_file = prog_dir / "ir" / "IR.json"
                    if not ir_file.exists():
                        continue

                    try:
                        with open(ir_file) as f:
                            ir_data = json.load(f)

                        complexity = ir_data.get("metadata", {}).get("complexity", {})
                        equivalic = complexity.get("equivalic", {})
                        conversion_risk_data = equivalic.get("conversion_risk", {})
                        effort_data = equivalic.get("estimated_effort", {})

                        loc = 0
                        for src_file in prog_dir.glob("*.cbl"):
                            try:
                                loc = sum(1 for _ in open(src_file))
                            except Exception:
                                pass
                        if loc == 0:
                            # Fallback: count from IR metadata
                            loc = ir_data.get("metadata", {}).get("lines_of_code", 0)

                        token_multiplier = equivalic.get("estimated_token_multiplier", 1.5)

                        metrics[program_name] = {
                            "name": program_name,
                            "equivalic_score": equivalic.get("equivalic_score", 0.0),
                            "tshirt_size": equivalic.get("tshirt_size", "STANDARD"),
                            "loc": loc,
                            "execution_env": ir_data.get("metadata", {}).get(
                                "execution_environment", "BATCH"
                            ),
                            "node_kind": "COBOL_PROGRAM",
                            "conversion_risk": conversion_risk_data.get("risk_level", "MEDIUM"),
                            "estimated_effort_weeks": effort_data.get(
                                "adjusted_person_weeks",
                                _DEFAULT_EFFORT_WEEKS.get(equivalic.get("tshirt_size", "STANDARD"), 0.5),
                            ),
                            "token_multiplier": token_multiplier,
                            "dependencies": [],   # filled by adjacency builder
                            "dependents": [],      # filled by adjacency builder
                        }
                    except Exception as e:
                        self.logger.warning(f"Could not load IR for {program_name}: {e}")

            # For programs in classification report but without IR files, add stubs.
            # Use the environment key from programs_by_environment so that
            # JCL/copybook programs are correctly tagged instead of defaulting
            # to BATCH.
            program_env_lookup: Dict[str, str] = {}
            for env_key, prog_list in programs_by_env.items():
                for pname in prog_list:
                    program_env_lookup[pname] = env_key.upper()

            _stub_kind = {
                "JCL": "JCL",
                "COPYBOOK": "COPYBOOK",
                "UTILITY": "EXTERNAL_REFERENCE",
                "BATCH": "COBOL_PROGRAM",
                "CICS": "COBOL_PROGRAM",
                "ONLINE": "COBOL_PROGRAM",
            }
            for name in all_program_names:
                if name not in metrics:
                    env = program_env_lookup.get(name, "BATCH")
                    tshirt = "AUTOMATED" if env in ("JCL", "COPYBOOK", "UTILITY") else "STANDARD"
                    metrics[name] = {
                        "name": name,
                        "equivalic_score": 0.0,
                        "tshirt_size": tshirt,
                        "loc": 0,
                        "execution_env": env,
                        "node_kind": _stub_kind.get(env, "COBOL_PROGRAM"),
                        "conversion_risk": "LOW" if env in ("JCL", "COPYBOOK", "UTILITY") else "MEDIUM",
                        "estimated_effort_weeks": _DEFAULT_EFFORT_WEEKS.get(tshirt, 0.5),
                        "token_multiplier": 1.5,
                        "dependencies": [],
                        "dependents": [],
                    }

        except Exception as e:
            self.logger.warning(f"Error loading program metrics: {e}", exc_info=True)

        self.logger.info(f"Loaded metrics for {len(metrics)} programs")
        return metrics

    def _edge_sql_reference_targets(self, dep_graph: Dict[str, Any]) -> set:
        """Symbols that appear as SQL/DB2 edge targets (not COBOL program nodes)."""
        targets: set = set()
        for edge in dep_graph.get("edges", []) or []:
            et = str(edge.get("type") or "").upper().replace(" ", "_")
            if et in ("DB2_TABLE", "SQL_TABLE", "TABLE_REFERENCE"):
                callee = (
                    edge.get("target")
                    or edge.get("callee")
                    or edge.get("to")
                    or ""
                )
                if callee:
                    targets.add(str(callee).strip())
        return targets

    def _build_adjacency_from_graph(
        self, dep_graph: Dict
    ) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
        """
        Convert dependency graph nodes/edges to adjacency lists.
        Edge direction: caller → callee (A calls B = A → B).

        Returns:
            (forward_adj, reverse_adj)
            forward_adj[caller] = [callee, ...]
            reverse_adj[callee] = [caller, ...]
        """
        forward_adj: Dict[str, List[str]] = {}
        reverse_adj: Dict[str, List[str]] = {}

        # Initialise all nodes
        for node in dep_graph.get("nodes", []):
            name = node.get("id") or node.get("name") or node.get("program_name", "")
            if name:
                forward_adj.setdefault(name, [])
                reverse_adj.setdefault(name, [])

        # Add edges
        for edge in dep_graph.get("edges", []):
            # Support both {source, target} and {caller, callee} schemas
            caller = edge.get("source") or edge.get("caller") or edge.get("from", "")
            callee = edge.get("target") or edge.get("callee") or edge.get("to", "")
            if not caller or not callee:
                continue

            forward_adj.setdefault(caller, [])
            reverse_adj.setdefault(callee, [])
            forward_adj.setdefault(callee, [])
            reverse_adj.setdefault(caller, [])

            if callee not in forward_adj[caller]:
                forward_adj[caller].append(callee)
            if caller not in reverse_adj[callee]:
                reverse_adj[callee].append(caller)

        return forward_adj, reverse_adj

    # ── Tarjan's SCC ─────────────────────────────────────────────────────────

    def _find_sccs(
        self, adjacency: Dict[str, List[str]]
    ) -> List[List[str]]:
        """
        Tarjan's SCC algorithm.
        Returns list of SCCs (each is a list of program names).
        Single-node SCCs are included.
        """
        index_counter = [0]
        stack: List[str] = []
        lowlink: Dict[str, int] = {}
        index: Dict[str, int] = {}
        on_stack: Dict[str, bool] = {}
        sccs: List[List[str]] = []

        def strongconnect(v: str) -> None:
            index[v] = index_counter[0]
            lowlink[v] = index_counter[0]
            index_counter[0] += 1
            stack.append(v)
            on_stack[v] = True

            for w in adjacency.get(v, []):
                if w not in index:
                    strongconnect(w)
                    lowlink[v] = min(lowlink[v], lowlink[w])
                elif on_stack.get(w, False):
                    lowlink[v] = min(lowlink[v], index[w])

            # Root of SCC
            if lowlink[v] == index[v]:
                scc: List[str] = []
                while True:
                    w = stack.pop()
                    on_stack[w] = False
                    scc.append(w)
                    if w == v:
                        break
                sccs.append(scc)

        # Use iterative DFS to avoid Python recursion limit on large graphs
        for node in list(adjacency.keys()):
            if node not in index:
                # Iterative Tarjan's using explicit call stack
                call_stack = [(node, iter(adjacency.get(node, [])))]
                index[node] = index_counter[0]
                lowlink[node] = index_counter[0]
                index_counter[0] += 1
                stack.append(node)
                on_stack[node] = True

                while call_stack:
                    v, children = call_stack[-1]
                    try:
                        w = next(children)
                        if w not in index:
                            index[w] = index_counter[0]
                            lowlink[w] = index_counter[0]
                            index_counter[0] += 1
                            stack.append(w)
                            on_stack[w] = True
                            call_stack.append((w, iter(adjacency.get(w, []))))
                        elif on_stack.get(w, False):
                            lowlink[v] = min(lowlink[v], index[w])
                    except StopIteration:
                        call_stack.pop()
                        if call_stack:
                            parent, _ = call_stack[-1]
                            lowlink[parent] = min(lowlink[parent], lowlink[v])

                        # Check if v is root of SCC
                        if lowlink[v] == index[v]:
                            scc: List[str] = []
                            while True:
                                w = stack.pop()
                                on_stack[w] = False
                                scc.append(w)
                                if w == v:
                                    break
                            sccs.append(scc)

        self.logger.info(f"Found {len(sccs)} SCCs from {len(adjacency)} nodes")
        return sccs


    # ── Dependency Layers ─────────────────────────────────────────────────────

    def _compute_dependency_layers(
        self,
        adjacency: Dict[str, List[str]],
        sccs: List[List[str]],
    ) -> List[List[str]]:
        """
        Collapse SCCs into super-nodes, compute layers via BFS from sources.

        Layer 0 = programs with no callees (leaf services / utilities).
        Layer N = programs whose callees are all in layers < N.

        Returns list of layers, each layer is a list of program names.
        """
        # Map each program to its SCC index
        program_to_scc: Dict[str, int] = {}
        for scc_idx, scc in enumerate(sccs):
            for prog in scc:
                program_to_scc[prog] = scc_idx

        # Build condensation DAG: scc_idx → set of scc_idx it depends on
        condensation: Dict[int, set] = {i: set() for i in range(len(sccs))}
        for caller, callees in adjacency.items():
            caller_scc = program_to_scc.get(caller)
            if caller_scc is None:
                continue
            for callee in callees:
                callee_scc = program_to_scc.get(callee)
                if callee_scc is None or callee_scc == caller_scc:
                    continue
                condensation[caller_scc].add(callee_scc)

        # BFS layering on condensation DAG
        # Layer 0 = super-nodes with no outgoing edges (no callees)
        scc_layer: Dict[int, int] = {}
        in_degree: Dict[int, int] = {i: 0 for i in range(len(sccs))}

        # Compute in-degree in the *reverse* condensation
        # (we want layer 0 = no dependencies, i.e., no outgoing edges in forward adj)
        # So we do BFS from nodes with no callees (out-degree 0 in condensation)
        out_degree = {i: len(condensation[i]) for i in range(len(sccs))}

        from collections import deque
        queue: deque = deque()
        for scc_idx in range(len(sccs)):
            if out_degree[scc_idx] == 0:
                scc_layer[scc_idx] = 0
                queue.append(scc_idx)

        # Build reverse condensation for BFS propagation
        reverse_condensation: Dict[int, List[int]] = {i: [] for i in range(len(sccs))}
        for scc_idx, deps in condensation.items():
            for dep_scc in deps:
                reverse_condensation[dep_scc].append(scc_idx)

        # Track remaining unresolved dependencies per SCC
        remaining_deps: Dict[int, int] = {i: len(condensation[i]) for i in range(len(sccs))}

        while queue:
            current = queue.popleft()
            current_layer = scc_layer[current]

            for parent_scc in reverse_condensation[current]:
                # parent depends on current; parent's layer >= current_layer + 1
                new_layer = current_layer + 1
                if scc_layer.get(parent_scc, -1) < new_layer:
                    scc_layer[parent_scc] = new_layer

                remaining_deps[parent_scc] -= 1
                if remaining_deps[parent_scc] == 0:
                    queue.append(parent_scc)

        # Assign unresolved SCCs (disconnected nodes) to layer 0
        for scc_idx in range(len(sccs)):
            if scc_idx not in scc_layer:
                scc_layer[scc_idx] = 0

        # Build layer list: layer_idx → [program_names]
        max_layer = max(scc_layer.values(), default=0)
        layers: List[List[str]] = [[] for _ in range(max_layer + 1)]
        for scc_idx, layer_idx in scc_layer.items():
            for prog in sccs[scc_idx]:
                layers[layer_idx].append(prog)

        self.logger.info(
            f"Computed {len(layers)} dependency layers from {len(sccs)} SCCs"
        )
        return layers


    # ── Wave Assignment ───────────────────────────────────────────────────────

    def _assign_waves(
        self,
        layers: List[List[str]],
        program_metrics: Dict[str, Dict[str, Any]],
        conversion_statuses: Dict[str, str],
        operational_groups: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        # New grouped path (optional, backward compatible).
        if self.enable_operational_grouping and operational_groups and operational_groups.get("groups"):
            grouped = self._assign_waves_with_operational_groups(
                layers, program_metrics, conversion_statuses, operational_groups
            )
            if grouped is not None:
                return grouped

        # Legacy path remains default/fallback behavior.
        return self._assign_waves_legacy(layers, program_metrics, conversion_statuses)

    def _assign_waves_legacy(
        self,
        layers: List[List[str]],
        program_metrics: Dict[str, Dict[str, Any]],
        conversion_statuses: Dict[str, str],
    ) -> List[Dict[str, Any]]:
        """
        Assign programs to waves.

        UTILITY programs (system-provided, no user source) are placed in a
        final reference wave. JCL and COPYBOOK graph nodes are kept in
        dependency-ordered waves for visibility but are tagged with
        ``requires_ir: false`` / ``conversion_mode`` so the Conversion Engine
        does not treat them as COBOL programs with per-program IR trees
        (see ``wave_plan_program_contract`` and conversion-engine-hld §6).

        Within each dependency layer, sub-group by T-shirt size:
          AUTOMATED → STANDARD → COMPLEX → CRITICAL_RISK
        DEFERRED programs are excluded.
        Oversized sub-waves are sliced by max_programs_per_wave / max_loc_per_wave.
        Small sub-waves (< 3 programs) are merged into adjacent sub-waves.

        Returns list of wave dicts (without metrics — caller adds those).
        """
        # UTILITY + SQL_REFERENCE (DB2 table symbols on edges) are non-convertible.
        # JCL/COPYBOOK remain in normal waves with contract fields.
        NON_CONVERTIBLE_ENVS = {'UTILITY', 'SQL_REFERENCE'}

        # Collect candidate sub-waves: (layer_idx, tshirt_order, [programs])
        sub_waves: List[List[str]] = []
        non_convertible_programs: List[str] = []

        for layer_idx, layer_programs in enumerate(layers):
            # Filter out DEFERRED programs
            active_programs = [
                p for p in layer_programs
                if self._get_status(conversion_statuses, p) != "DEFERRED"
            ]
            if not active_programs:
                continue

            # Separate non-convertible types (utilities) from convertible programs
            convertible = []
            for prog in active_programs:
                env = program_metrics.get(prog, {}).get("execution_env", "BATCH").upper()
                if env in NON_CONVERTIBLE_ENVS:
                    non_convertible_programs.append(prog)
                else:
                    convertible.append(prog)

            if not convertible:
                continue

            # Group by T-shirt size
            tshirt_groups: Dict[int, List[str]] = {}
            for prog in convertible:
                m = program_metrics.get(prog, {})
                tshirt = m.get("tshirt_size", "STANDARD")
                order = _TSHIRT_ORDER.get(tshirt, 1)
                tshirt_groups.setdefault(order, []).append(prog)

            # Sort each group by Equivalic score ascending (easiest first)
            ordered_groups: List[List[str]] = []
            for order_key in sorted(tshirt_groups.keys()):
                group = sorted(
                    tshirt_groups[order_key],
                    key=lambda p: program_metrics.get(p, {}).get("equivalic_score", 0.0),
                )
                ordered_groups.append(group)

            # Merge small groups (< 3) into adjacent groups
            merged: List[List[str]] = []
            for group in ordered_groups:
                if merged and len(group) < 3:
                    merged[-1].extend(group)
                else:
                    merged.append(group)

            sub_waves.extend(merged)

        # Slice oversized sub-waves by capacity
        final_sub_waves: List[List[str]] = []
        for group in sub_waves:
            current_slice: List[str] = []
            current_loc = 0
            for prog in group:
                loc = program_metrics.get(prog, {}).get("loc", 0)
                if current_slice and (
                    len(current_slice) >= self.max_programs_per_wave
                    or current_loc + loc > self.max_loc_per_wave
                ):
                    final_sub_waves.append(current_slice)
                    current_slice = []
                    current_loc = 0
                current_slice.append(prog)
                current_loc += loc
            if current_slice:
                final_sub_waves.append(current_slice)

        # Build wave dicts for convertible COBOL programs
        waves: List[Dict[str, Any]] = []
        for wave_idx, prog_list in enumerate(final_sub_waves):
            wave_num = wave_idx + 1
            wave_id = f"wave_{wave_num}"

            # Determine label from dominant T-shirt size
            tshirt_counts: Dict[str, int] = {}
            for prog in prog_list:
                ts = program_metrics.get(prog, {}).get("tshirt_size", "STANDARD")
                tshirt_counts[ts] = tshirt_counts.get(ts, 0) + 1
            dominant_ts = max(tshirt_counts, key=tshirt_counts.get) if tshirt_counts else "STANDARD"
            label = f"Wave {wave_num}: {dominant_ts.replace('_', ' ').title()} Programs"

            # Build program entries
            program_entries = []
            for prog in prog_list:
                m = program_metrics.get(prog, {})
                env = m.get("execution_env", "BATCH")
                entry = {
                    "name": prog,
                    "equivalic_score": m.get("equivalic_score", 0.0),
                    "tshirt_size": m.get("tshirt_size", "STANDARD"),
                    "loc": m.get("loc", 0),
                    "execution_env": env,
                    "node_kind": m.get("node_kind", "COBOL_PROGRAM"),
                    "conversion_risk": m.get("conversion_risk", "MEDIUM"),
                    "estimated_effort_weeks": m.get("estimated_effort_weeks", 1.0),
                    "dependency_layer": self._find_layer_for_program(prog, layers),
                    "dependencies": m.get("dependencies", []),
                    "dependents": m.get("dependents", []),
                }
                entry.update(wave_plan_program_contract(env))
                program_entries.append(entry)

            waves.append({
                "wave_id": wave_id,
                "wave_index": wave_idx,
                "label": label,
                "status": "PENDING",
                "convertible": True,
                "start_date": None,
                "end_date": None,
                "actual_cost": 0,
                "programs": program_entries,
                "metrics": {},  # populated by caller
            })

        # Append non-convertible programs (utilities, SQL table symbols, …) as a final
        # reference wave — tracking/visibility only (ISSUE-13).
        if non_convertible_programs:
            nc_wave_idx = len(waves)
            nc_wave_num = nc_wave_idx + 1
            nc_wave_id = f"wave_{nc_wave_num}"

            nc_entries = []
            for prog in sorted(non_convertible_programs):
                m = program_metrics.get(prog, {})
                env = m.get("execution_env", "UTILITY")
                nc_entry = {
                    "name": prog,
                    "equivalic_score": m.get("equivalic_score", 0.0),
                    "tshirt_size": m.get("tshirt_size", "AUTOMATED"),
                    "loc": m.get("loc", 0),
                    "execution_env": env,
                    "node_kind": m.get("node_kind", "EXTERNAL_REFERENCE"),
                    "conversion_risk": m.get("conversion_risk", "LOW"),
                    "estimated_effort_weeks": m.get("estimated_effort_weeks", 0.1),
                    "dependency_layer": self._find_layer_for_program(prog, layers),
                    "dependencies": m.get("dependencies", []),
                    "dependents": m.get("dependents", []),
                }
                nc_entry.update(wave_plan_program_contract(env))
                nc_entries.append(nc_entry)

            waves.append({
                "wave_id": nc_wave_id,
                "wave_index": nc_wave_idx,
                "label": f"Wave {nc_wave_num}: Non-Convertible References (utilities, SQL, …)",
                "status": "PENDING",
                "convertible": False,
                "start_date": None,
                "end_date": None,
                "actual_cost": 0,
                "programs": nc_entries,
                "metrics": {},
            })

            self.logger.info(
                f"Moved {len(non_convertible_programs)} non-convertible utility programs "
                f"to final wave {nc_wave_id}"
            )

        self.logger.info(f"Assigned {sum(len(w['programs']) for w in waves)} programs to {len(waves)} waves")
        return waves

    def _assign_waves_with_operational_groups(
        self,
        layers: List[List[str]],
        program_metrics: Dict[str, Dict[str, Any]],
        conversion_statuses: Dict[str, str],
        operational_groups: Dict[str, Any],
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Group-aware wave assignment.
        - Honors optional operational groups from manifest
        - Preserves dependency-layer order at group granularity
        - Keeps legacy assignment for ungrouped programs
        """
        groups = operational_groups.get("groups", [])
        if not groups:
            return None

        NON_CONVERTIBLE_ENVS = {'UTILITY', 'SQL_REFERENCE'}
        layer_by_program = {
            p: idx for idx, layer in enumerate(layers) for p in layer
        }

        # Build program -> groups mapping (many-to-many).
        program_to_groups: Dict[str, List[Dict[str, Any]]] = {}
        normalized_groups: List[Dict[str, Any]] = []

        for raw in groups:
            if not isinstance(raw, dict):
                continue
            group_id = str(raw.get("group_id") or raw.get("id") or "").strip()
            if not group_id:
                continue
            members_raw = raw.get("members", [])
            members: List[str] = []
            for m in members_raw if isinstance(members_raw, list) else []:
                if isinstance(m, str):
                    name = m.strip()
                elif isinstance(m, dict):
                    name = str(m.get("name") or m.get("id") or "").strip()
                else:
                    name = ""
                if not name or name not in program_metrics:
                    continue
                if self._get_status(conversion_statuses, name) == "DEFERRED":
                    continue
                members.append(name)

            if not members:
                continue

            meta = {
                "group_id": group_id,
                "group_type": str(raw.get("group_type") or raw.get("type") or "OPERATIONAL").upper(),
                "must_be_atomic": bool(raw.get("must_be_atomic", True)),
                "priority": int(raw.get("priority", 1000)),
                "members": sorted(set(members)),
            }
            normalized_groups.append(meta)

            for name in meta["members"]:
                program_to_groups.setdefault(name, []).append(meta)

        # Strict mode: each JCL group becomes one primary wave.
        if self.strict_job_waves:
            strict = self._assign_waves_strict_job_groups(
                layers=layers,
                program_metrics=program_metrics,
                conversion_statuses=conversion_statuses,
                normalized_groups=normalized_groups,
                program_to_groups=program_to_groups,
            )
            if strict is not None:
                return strict

        # Build group-aligned waves.
        grouped_waves: List[Dict[str, Any]] = []
        grouped_programs: set = set()

        sorted_groups = sorted(
            normalized_groups,
            key=lambda g: (
                max(layer_by_program.get(p, 0) for p in g["members"]),
                g.get("priority", 1000),
                g["group_id"],
            ),
        )

        for g in sorted_groups:
            members = [p for p in g["members"] if p in program_metrics]
            if not members:
                continue

            convertible_members: List[str] = []
            for p in members:
                env = str(program_metrics.get(p, {}).get("execution_env", "BATCH")).upper()
                if env not in NON_CONVERTIBLE_ENVS:
                    convertible_members.append(p)

            if not convertible_members:
                continue

            # Atomic groups stay intact in one wave.
            prog_list = sorted(
                set(convertible_members),
                key=lambda p: (
                    self._find_layer_for_program(p, layers),
                    _TSHIRT_ORDER.get(program_metrics.get(p, {}).get("tshirt_size", "STANDARD"), 1),
                    program_metrics.get(p, {}).get("equivalic_score", 0.0),
                    p,
                ),
            )

            group_layer = max(self._find_layer_for_program(p, layers) for p in prog_list)
            grouped_programs.update(prog_list)

            program_entries = []
            for prog in prog_list:
                m = program_metrics.get(prog, {})
                env = m.get("execution_env", "BATCH")
                entry = {
                    "name": prog,
                    "equivalic_score": m.get("equivalic_score", 0.0),
                    "tshirt_size": m.get("tshirt_size", "STANDARD"),
                    "loc": m.get("loc", 0),
                    "execution_env": env,
                    "node_kind": m.get("node_kind", "COBOL_PROGRAM"),
                    "conversion_risk": m.get("conversion_risk", "MEDIUM"),
                    "estimated_effort_weeks": m.get("estimated_effort_weeks", 1.0),
                    "dependency_layer": self._find_layer_for_program(prog, layers),
                    "dependencies": m.get("dependencies", []),
                    "dependents": m.get("dependents", []),
                    "operational_group_id": g["group_id"],
                    "operational_group_type": g["group_type"],
                    "operational_group_atomic": g["must_be_atomic"],
                    "execution_contexts": sorted({
                        ctx.get("group_id")
                        for ctx in program_to_groups.get(prog, [])
                        if ctx.get("group_id")
                    }),
                    "shared_across_groups": len(program_to_groups.get(prog, [])) > 1,
                }
                entry.update(wave_plan_program_contract(env))
                program_entries.append(entry)

            grouped_waves.append({
                "wave_id": "",
                "wave_index": -1,
                "label": f"Group {g['group_id']} ({g['group_type']})",
                "status": "PENDING",
                "convertible": True,
                "start_date": None,
                "end_date": None,
                "actual_cost": 0,
                "programs": program_entries,
                "metrics": {},
                "_planning_min_layer": group_layer,
            })

        # Assign remaining (ungrouped) programs via legacy path.
        if grouped_programs:
            reduced_layers = []
            for layer in layers:
                reduced = [p for p in layer if p not in grouped_programs]
                if reduced:
                    reduced_layers.append(reduced)
            remaining_waves = self._assign_waves_legacy(
                reduced_layers, program_metrics, conversion_statuses
            )
            for rw in remaining_waves:
                if rw.get("convertible", True):
                    rw["_planning_min_layer"] = min(
                        (p.get("dependency_layer", 0) for p in rw.get("programs", [])),
                        default=0,
                    )
                grouped_waves.append(rw)
        else:
            # No effective grouped members; let caller fallback to legacy behavior.
            return None

        # Merge and normalize ordering by planning layer.
        ordered = sorted(
            grouped_waves,
            key=lambda w: (
                1 if not w.get("convertible", True) else 0,
                w.get("_planning_min_layer", 0),
                w.get("label", ""),
            ),
        )
        for idx, wave in enumerate(ordered):
            wave_num = idx + 1
            wave["wave_index"] = idx
            wave["wave_id"] = f"wave_{wave_num}"
            if wave.get("label", "").startswith("Group "):
                # Keep group-identifying labels stable while numbering changes.
                wave["label"] = f"Wave {wave_num}: {wave['label']}"
            elif not wave.get("label", "").startswith("Wave "):
                wave["label"] = f"Wave {wave_num}: Programs"
            wave.pop("_planning_min_layer", None)

        self.logger.info(
            f"Assigned grouped waves: {sum(len(w.get('programs', [])) for w in ordered)} "
            f"program rows across {len(ordered)} waves"
        )
        return ordered

    def _assign_waves_strict_job_groups(
        self,
        *,
        layers: List[List[str]],
        program_metrics: Dict[str, Dict[str, Any]],
        conversion_statuses: Dict[str, str],
        normalized_groups: List[Dict[str, Any]],
        program_to_groups: Dict[str, List[Dict[str, Any]]],
    ) -> Optional[List[Dict[str, Any]]]:
        """
        Strict job-wave mode:
          - one JCL_JOB group -> one primary wave
          - optional ungrouped convertible wave
          - optional ungrouped reference wave
        """
        jcl_groups = [g for g in normalized_groups if g.get("group_type") == "JCL_JOB"]
        if not jcl_groups:
            return None

        grouped_waves: List[Dict[str, Any]] = []
        grouped_programs: set = set()
        NON_CONVERTIBLE_ENVS = {"UTILITY", "SQL_REFERENCE", "COPYBOOK", "JCL"}

        def _entry(prog: str, group_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            m = program_metrics.get(prog, {})
            env = m.get("execution_env", "BATCH")
            entry = {
                "name": prog,
                "equivalic_score": m.get("equivalic_score", 0.0),
                "tshirt_size": m.get("tshirt_size", "STANDARD"),
                "loc": m.get("loc", 0),
                "execution_env": env,
                "node_kind": m.get("node_kind", "COBOL_PROGRAM"),
                "conversion_risk": m.get("conversion_risk", "MEDIUM"),
                "estimated_effort_weeks": m.get("estimated_effort_weeks", 1.0),
                "dependency_layer": self._find_layer_for_program(prog, layers),
                "dependencies": m.get("dependencies", []),
                "dependents": m.get("dependents", []),
                "execution_contexts": sorted({
                    ctx.get("group_id")
                    for ctx in program_to_groups.get(prog, [])
                    if ctx.get("group_id")
                }),
                "shared_across_groups": len(program_to_groups.get(prog, [])) > 1,
            }
            if group_meta is not None:
                entry.update(
                    {
                        "operational_group_id": group_meta["group_id"],
                        "operational_group_type": group_meta["group_type"],
                        "operational_group_atomic": group_meta["must_be_atomic"],
                    }
                )
            entry.update(wave_plan_program_contract(env))
            return entry

        sorted_jcl_groups = sorted(
            jcl_groups,
            key=lambda g: (
                max(self._find_layer_for_program(p, layers) for p in g["members"]) if g["members"] else 0,
                g.get("priority", 1000),
                g["group_id"],
            ),
        )

        for g in sorted_jcl_groups:
            members = [p for p in g["members"] if p in program_metrics]
            members = [p for p in members if self._get_status(conversion_statuses, p) != "DEFERRED"]
            if not members:
                continue
            grouped_programs.update(members)
            prog_list = sorted(
                set(members),
                key=lambda p: (
                    self._find_layer_for_program(p, layers),
                    _TSHIRT_ORDER.get(program_metrics.get(p, {}).get("tshirt_size", "STANDARD"), 1),
                    program_metrics.get(p, {}).get("equivalic_score", 0.0),
                    p,
                ),
            )
            entries = [_entry(p, g) for p in prog_list]
            has_convertible = any(e.get("requires_ir", False) for e in entries)
            grouped_waves.append(
                {
                    "wave_id": "",
                    "wave_index": -1,
                    "label": f"Group {g['group_id']} ({g['group_type']})",
                    "status": "PENDING",
                    "convertible": bool(has_convertible),
                    "start_date": None,
                    "end_date": None,
                    "actual_cost": 0,
                    "programs": entries,
                    "metrics": {},
                    "_planning_min_layer": min((e.get("dependency_layer", 0) for e in entries), default=0),
                }
            )

        # Ungrouped fallback waves
        ungrouped = [
            p for p in program_metrics.keys()
            if p not in grouped_programs and self._get_status(conversion_statuses, p) != "DEFERRED"
        ]
        ungrouped_convertible = []
        ungrouped_reference = []
        for p in ungrouped:
            env = str(program_metrics.get(p, {}).get("execution_env", "BATCH")).upper()
            if env in NON_CONVERTIBLE_ENVS:
                ungrouped_reference.append(p)
            else:
                ungrouped_convertible.append(p)

        if ungrouped_convertible:
            prog_list = sorted(
                ungrouped_convertible,
                key=lambda p: (
                    self._find_layer_for_program(p, layers),
                    _TSHIRT_ORDER.get(program_metrics.get(p, {}).get("tshirt_size", "STANDARD"), 1),
                    program_metrics.get(p, {}).get("equivalic_score", 0.0),
                    p,
                ),
            )
            entries = [_entry(p, None) for p in prog_list]
            grouped_waves.append(
                {
                    "wave_id": "",
                    "wave_index": -1,
                    "label": "Ungrouped Convertible Programs",
                    "status": "PENDING",
                    "convertible": True,
                    "start_date": None,
                    "end_date": None,
                    "actual_cost": 0,
                    "programs": entries,
                    "metrics": {},
                    "_planning_min_layer": min((e.get("dependency_layer", 0) for e in entries), default=0),
                }
            )

        if ungrouped_reference:
            prog_list = sorted(
                ungrouped_reference,
                key=lambda p: (
                    self._find_layer_for_program(p, layers),
                    p,
                ),
            )
            entries = [_entry(p, None) for p in prog_list]
            grouped_waves.append(
                {
                    "wave_id": "",
                    "wave_index": -1,
                    "label": "Non-Convertible References (ungrouped)",
                    "status": "PENDING",
                    "convertible": False,
                    "start_date": None,
                    "end_date": None,
                    "actual_cost": 0,
                    "programs": entries,
                    "metrics": {},
                    "_planning_min_layer": min((e.get("dependency_layer", 0) for e in entries), default=0),
                }
            )

        ordered = sorted(
            grouped_waves,
            key=lambda w: (
                1 if not w.get("convertible", True) else 0,
                w.get("_planning_min_layer", 0),
                w.get("label", ""),
            ),
        )
        for idx, wave in enumerate(ordered):
            wave_num = idx + 1
            wave["wave_index"] = idx
            wave["wave_id"] = f"wave_{wave_num}"
            if wave.get("label", "").startswith("Group "):
                wave["label"] = f"Wave {wave_num}: {wave['label']}"
            elif not wave.get("label", "").startswith("Wave "):
                wave["label"] = f"Wave {wave_num}: {wave['label']}"
            wave.pop("_planning_min_layer", None)

        self.logger.info(
            f"Assigned strict job waves: {sum(len(w.get('programs', [])) for w in ordered)} "
            f"program rows across {len(ordered)} waves"
        )
        return ordered

    def _find_layer_for_program(self, prog: str, layers: List[List[str]]) -> int:
        """Return the dependency layer index for a program."""
        for idx, layer in enumerate(layers):
            if prog in layer:
                return idx
        return 0

    def _get_status(self, conversion_statuses: Dict, program_name: str) -> str:
        """Extract status string from conversion_statuses dict (handles both str and dict values)."""
        val = conversion_statuses.get(program_name)
        if val is None:
            return "NOT_STARTED"
        if isinstance(val, dict):
            return val.get("status", "NOT_STARTED")
        return str(val)


    # ── Wave Metrics ──────────────────────────────────────────────────────────

    def _compute_wave_metrics(
        self, wave: Dict[str, Any], program_metrics: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Compute effort, LLM cost, testing effort, risk score for a wave.

        LLM cost formula:
          input_tokens  = LOC × tokens_per_loc
          output_tokens = input_tokens × token_multiplier
          program_cost  = (input_tokens × cost_per_1k_input / 1000)
                        + (output_tokens × cost_per_1k_output / 1000)
        """
        programs = wave.get("programs", [])
        if not programs:
            return {
                "program_count": 0,
                "total_loc": 0,
                "total_effort_weeks": 0.0,
                "testing_effort_weeks": 0.0,
                "llm_cost_estimate": 0.0,
                "aggregate_risk_score": 0.0,
                "requires_architect_review": False,
                "automation_level": "0%",
            }

        total_loc = 0
        total_effort = 0.0
        total_llm_cost = 0.0
        weighted_risk_sum = 0.0
        total_weight = 0
        has_critical = False
        automated_count = 0

        for prog_entry in programs:
            prog_name = prog_entry.get("name", "")
            m = program_metrics.get(prog_name, prog_entry)

            loc = m.get("loc", prog_entry.get("loc", 0))
            effort = m.get("estimated_effort_weeks", prog_entry.get("estimated_effort_weeks", 1.0)) or 0.0
            token_multiplier = m.get("token_multiplier", 1.5)
            equivalic_score = m.get("equivalic_score", prog_entry.get("equivalic_score", 0.0)) or 0.0
            tshirt = m.get("tshirt_size", prog_entry.get("tshirt_size", "STANDARD"))

            total_loc += loc
            total_effort += effort

            # LLM cost
            input_tokens = loc * self.tokens_per_loc
            output_tokens = input_tokens * token_multiplier
            program_cost = (
                (input_tokens * self.cost_per_1k_input_tokens / 1000)
                + (output_tokens * self.cost_per_1k_output_tokens / 1000)
            )
            total_llm_cost += program_cost

            # Weighted risk (weighted by LOC)
            weight = max(loc, 1)
            weighted_risk_sum += equivalic_score * weight
            total_weight += weight

            if tshirt == "CRITICAL_RISK":
                has_critical = True
            if tshirt == "AUTOMATED":
                automated_count += 1

        aggregate_risk = weighted_risk_sum / total_weight if total_weight > 0 else 0.0
        testing_effort = total_effort * self.testing_ratio
        automation_pct = int(automated_count / len(programs) * 100) if programs else 0

        return {
            "program_count": len(programs),
            "total_loc": total_loc,
            "total_effort_weeks": round(total_effort, 2),
            "testing_effort_weeks": round(testing_effort, 2),
            "llm_cost_estimate": round(total_llm_cost, 2),
            "aggregate_risk_score": round(aggregate_risk, 2),
            "requires_architect_review": has_critical,
            "automation_level": f"{automation_pct}%",
        }


    # ── Strangler Fig ─────────────────────────────────────────────────────────

    def _compute_strangler_fig_bridges(
        self,
        forward_adj: Dict[str, List[str]],
        reverse_adj: Dict[str, List[str]],
        conversion_statuses: Dict[str, Any],
        waves: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Identify interface stubs needed between converted and DEFERRED programs.

        Forward scan (JAVA_TO_COBOL):
            For each non-DEFERRED program P that calls a DEFERRED program D,
            generate a bridge: P → D, direction=JAVA_TO_COBOL.

        Reverse scan (COBOL_TO_JAVA):
            For each DEFERRED program D that calls a non-DEFERRED program C,
            generate a bridge: D → C, direction=COBOL_TO_JAVA.

        stub_complexity:
            LOW    if callee equivalic_score <= 30  (AUTOMATED)
            MEDIUM if callee equivalic_score <= 50  (STANDARD)
            HIGH   if callee equivalic_score >  50  (COMPLEX / CRITICAL_RISK)

        needed_in_wave:
            JAVA_TO_COBOL  → wave where the caller (non-DEFERRED) is assigned
            COBOL_TO_JAVA  → earliest wave where any callee (non-DEFERRED) is assigned

        wrapper_type:
            JAVA_TO_COBOL  → null  (Java calls COBOL stub directly)
            COBOL_TO_JAVA  → MQ if callee execution_env == BATCH, else REST_API
        """
        # Build lookup: program_name → wave_id
        program_to_wave: Dict[str, str] = {}
        # Build lookup: program_name → program entry dict (for execution_env, equivalic_score)
        program_entry_map: Dict[str, Dict[str, Any]] = {}
        for wave in waves:
            for prog_entry in wave.get("programs", []):
                name = prog_entry.get("name", "")
                if name:
                    program_to_wave[name] = wave["wave_id"]
                    program_entry_map[name] = prog_entry

        def _stub_complexity(callee_name: str) -> str:
            entry = program_entry_map.get(callee_name, {})
            score = entry.get("equivalic_score", 0.0) or 0.0
            if score <= 30:
                return "LOW"
            elif score <= 50:
                return "MEDIUM"
            else:
                return "HIGH"

        def _wrapper_type_for_cobol_to_java(callee_name: str) -> str:
            entry = program_entry_map.get(callee_name, {})
            exec_env = entry.get("execution_env", "ONLINE")
            return "MQ" if exec_env == "BATCH" else "REST_API"

        bridges: List[Dict[str, Any]] = []
        # Use a set to deduplicate (caller, callee, direction) triples
        seen: set = set()

        # ── Forward scan: non-DEFERRED caller → DEFERRED callee ──────────────
        for caller, callees in forward_adj.items():
            caller_status = self._get_status(conversion_statuses, caller)
            if caller_status == "DEFERRED":
                continue  # handled in reverse scan
            caller_wave = program_to_wave.get(caller)
            if caller_wave is None:
                continue  # caller not in any wave (unknown program)

            for callee in callees:
                callee_status = self._get_status(conversion_statuses, callee)
                if callee_status != "DEFERRED":
                    continue  # not a cross-boundary edge

                key = (caller, callee, "JAVA_TO_COBOL")
                if key in seen:
                    continue
                seen.add(key)

                bridges.append({
                    "caller": caller,
                    "callee": callee,
                    "direction": "JAVA_TO_COBOL",
                    "needed_in_wave": caller_wave,
                    "communication_type": "CALL",
                    "stub_complexity": _stub_complexity(callee),
                    "wrapper_type": None,
                })

        # ── Reverse scan: DEFERRED caller → non-DEFERRED callee ──────────────
        for caller, callees in forward_adj.items():
            caller_status = self._get_status(conversion_statuses, caller)
            if caller_status != "DEFERRED":
                continue  # only DEFERRED programs as callers here

            for callee in callees:
                callee_status = self._get_status(conversion_statuses, callee)
                if callee_status == "DEFERRED":
                    continue  # both DEFERRED — no bridge needed

                callee_wave = program_to_wave.get(callee)
                if callee_wave is None:
                    continue  # callee not assigned to any wave

                key = (caller, callee, "COBOL_TO_JAVA")
                if key in seen:
                    continue
                seen.add(key)

                bridges.append({
                    "caller": caller,
                    "callee": callee,
                    "direction": "COBOL_TO_JAVA",
                    "needed_in_wave": callee_wave,
                    "communication_type": "CALL",
                    "stub_complexity": _stub_complexity(callee),
                    "wrapper_type": _wrapper_type_for_cobol_to_java(callee),
                })

        self.logger.info(f"Computed {len(bridges)} strangler fig bridges")
        return bridges

    # ── Status Tracking (Req 4) ───────────────────────────────────────────────

    def _load_conversion_statuses(
        self, project_dir: Path
    ) -> Dict[str, Dict[str, Any]]:
        """
        Load conversion_status.json from {project_dir}/analysis/conversion_status.json.
        Returns dict keyed by program name. Returns empty dict if file missing.
        """
        status_file = Path(project_dir) / "analysis" / "conversion_status.json"
        if not status_file.exists():
            return {}
        try:
            with open(status_file) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            self.logger.error(f"Failed to load conversion statuses from {status_file}: {e}")
            return {}

    def _save_conversion_statuses(
        self, project_dir: Path, statuses: Dict[str, Dict[str, Any]]
    ) -> None:
        """
        Persist conversion_status.json to {project_dir}/analysis/conversion_status.json.
        """
        analysis_dir = Path(project_dir) / "analysis"
        analysis_dir.mkdir(parents=True, exist_ok=True)
        status_file = analysis_dir / "conversion_status.json"
        try:
            with open(status_file, "w") as f:
                json.dump(statuses, f, indent=2, default=str)
        except OSError as e:
            self.logger.error(f"Failed to save conversion statuses to {status_file}: {e}")

    def update_program_status(
        self,
        project_dir: Path,
        program_name: str,
        new_status: str,
        blocked_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Update a program's conversion status. Auto-unblocks dependents when
        a program transitions to CONVERTED or DEFERRED.

        Returns:
            {
                "success": True,
                "program": str,
                "old_status": str,
                "new_status": str,
                "unblocked_programs": List[str],
            }
            or {"success": False, "error": str}
        """
        # Validate status
        if new_status not in _VALID_STATUSES:
            return {
                "success": False,
                "error": f"Invalid status '{new_status}'. Must be one of: {', '.join(sorted(_VALID_STATUSES))}",
            }

        # BLOCKED requires a reason
        if new_status == "BLOCKED" and not blocked_reason:
            return {
                "success": False,
                "error": "blocked_reason is required when status is BLOCKED",
            }

        plan_file = Path(project_dir) / "analysis" / "wave_plan.json"
        result: Dict[str, Any] = {}

        def _modifier(current_data: Optional[Dict]) -> Dict:
            nonlocal result

            if current_data is None:
                result = {"success": False, "error": "Wave plan not found. Generate a wave plan first."}
                raise ValueError("Wave plan missing")

            statuses: Dict[str, Dict[str, Any]] = current_data.get("conversion_statuses", {})

            if program_name not in statuses:
                result = {
                    "success": False,
                    "error": f"Program {program_name} not found in wave plan",
                }
                return current_data

            old_entry = statuses[program_name]
            old_status = old_entry.get("status", "NOT_STARTED") if isinstance(old_entry, dict) else str(old_entry)

            now = datetime.utcnow().isoformat() + "Z"

            # Build updated entry
            new_entry: Dict[str, Any] = {
                "status": new_status,
                "updated_at": now,
                "blocked_reason": blocked_reason if new_status == "BLOCKED" else None,
                "history": list(old_entry.get("history", [])) if isinstance(old_entry, dict) else [],
            }
            new_entry["history"].append({
                "status": new_status,
                "timestamp": now,
                "action": "status_update",
            })

            statuses[program_name] = new_entry
            current_data["conversion_statuses"] = statuses

            # Auto-unblock dependents when a program becomes CONVERTED or DEFERRED
            unblocked: List[str] = []
            if new_status in ("CONVERTED", "DEFERRED"):
                forward_adj = self._extract_forward_adj_from_plan(current_data)
                unblocked = self._auto_unblock_dependents(forward_adj, statuses, program_name)
                # Record auto-unblock transitions
                for prog in unblocked:
                    unblock_entry = statuses[prog]
                    unblock_entry["history"].append({
                        "status": "NOT_STARTED",
                        "timestamp": now,
                        "action": "auto_unblocked",
                    })

            result = {
                "success": True,
                "program": program_name,
                "old_status": old_status,
                "new_status": new_status,
                "unblocked_programs": unblocked,
            }
            return current_data

        try:
            self._locked_read_modify_write(plan_file, _modifier)
        except ValueError:
            pass  # result dict already contains the error
        except (filelock.Timeout, FileLockTimeoutError):
            return {"success": False, "error": "Could not acquire lock on wave plan. Try again."}
        except Exception as e:
            self.logger.error(f"Error updating program status: {e}", exc_info=True)
            return {"success": False, "error": str(e)}

        return result

    def _auto_unblock_dependents(
        self,
        adjacency: Dict[str, List[str]],
        statuses: Dict[str, Dict[str, Any]],
        program_name: str,
    ) -> List[str]:
        """
        Check if any BLOCKED programs can be unblocked after program_name's
        status changed to CONVERTED or DEFERRED.

        The `adjacency` parameter is the FORWARD adjacency (caller → callee).
        To find programs that depend on `program_name` (i.e., callers of it),
        we build the reverse adjacency on the fly.

        A BLOCKED program Q is unblocked when ALL of its callees (forward_adj[Q])
        have status CONVERTED or DEFERRED.

        Returns list of program names that were transitioned to NOT_STARTED.
        """
        # Build reverse adjacency: callee → list of callers
        reverse_adj: Dict[str, List[str]] = {}
        for caller, callees in adjacency.items():
            for callee in callees:
                reverse_adj.setdefault(callee, []).append(caller)

        # Find callers of program_name (programs that depend on it)
        callers_of_p = reverse_adj.get(program_name, [])

        unblocked: List[str] = []
        for q in callers_of_p:
            q_status = self._get_status(statuses, q)
            if q_status != "BLOCKED":
                continue

            # Check all callees of Q
            deps_of_q = adjacency.get(q, [])
            all_satisfied = all(
                self._get_status(statuses, dep) in ("CONVERTED", "DEFERRED")
                for dep in deps_of_q
            )

            if all_satisfied:
                # Transition Q to NOT_STARTED
                q_entry = statuses[q]
                if isinstance(q_entry, dict):
                    q_entry["status"] = "NOT_STARTED"
                    q_entry["updated_at"] = datetime.utcnow().isoformat() + "Z"
                    q_entry["blocked_reason"] = None
                else:
                    statuses[q] = {
                        "status": "NOT_STARTED",
                        "updated_at": datetime.utcnow().isoformat() + "Z",
                        "blocked_reason": None,
                        "history": [],
                    }
                unblocked.append(q)

        return unblocked

    # ── Wave Editing (Req 5) ──────────────────────────────────────────────────

    def _validate_dependency_constraints(
        self,
        adjacency: Dict[str, List[str]],
        waves: List[Dict],
        program_name: str,
        target_wave_idx: int,
    ) -> Optional[str]:
        """
        Returns an error message string if moving `program_name` to the wave at
        `target_wave_idx` would violate dependency ordering, or None if valid.

        Rules:
          - For each callee C of P: C must be in a wave with index <= target_wave_idx
            (P depends on C, so C must be converted first or at the same time).
          - For each caller R of P: R must be in a wave with index >= target_wave_idx
            (R depends on P, so P must be converted before or at the same time as R).
          - DEFERRED programs are excluded from both checks.
        """
        # Build a map: program_name → wave_index
        prog_to_wave_idx: Dict[str, int] = {}
        for wave in waves:
            widx = wave.get("wave_index", 0)
            for prog in wave.get("programs", []):
                prog_to_wave_idx[prog.get("name", "")] = widx

        # Build reverse adjacency: callee → list of callers
        reverse_adj: Dict[str, List[str]] = {}
        for caller, callees in adjacency.items():
            for callee in callees:
                reverse_adj.setdefault(callee, []).append(caller)

        # Check callees of P (programs that P depends on)
        for callee in adjacency.get(program_name, []):
            callee_wave_idx = prog_to_wave_idx.get(callee)
            if callee_wave_idx is None:
                # Not in any wave — likely DEFERRED or unknown; skip
                continue
            if callee_wave_idx > target_wave_idx:
                callee_wave_id = f"wave_{callee_wave_idx + 1}"
                return (
                    f"Cannot move {program_name} to wave_{target_wave_idx + 1} "
                    f"because it depends on {callee} in {callee_wave_id}"
                )

        # Check callers of P (programs that depend on P)
        for caller in reverse_adj.get(program_name, []):
            caller_wave_idx = prog_to_wave_idx.get(caller)
            if caller_wave_idx is None:
                continue
            if caller_wave_idx < target_wave_idx:
                caller_wave_id = f"wave_{caller_wave_idx + 1}"
                return (
                    f"Cannot move {program_name} to wave_{target_wave_idx + 1} "
                    f"because {caller} in {caller_wave_id} depends on {program_name}"
                )

        return None

    def move_program_to_wave(
        self, project_dir: Path, program_name: str, target_wave_id: str
    ) -> Dict[str, Any]:
        """
        Move a program from its current wave to `target_wave_id`, validating
        dependency ordering constraints first.

        Uses _locked_read_modify_write to prevent race conditions.
        Recomputes metrics for both the source and target waves after a valid move.
        Records the edit in edit_history.

        Returns:
            {"success": True, "program": ..., "from_wave": ..., "to_wave": ...}
            or {"success": False, "error": "..."}
        """
        plan_file = Path(project_dir) / "analysis" / "wave_plan.json"

        result: Dict[str, Any] = {}

        def _modifier(current_data: Optional[Dict]) -> Dict:
            nonlocal result

            if current_data is None:
                result = {"success": False, "error": "Wave plan not found"}
                raise ValueError("Wave plan missing")

            waves: List[Dict] = current_data.get("waves", [])

            # Locate the program in its current wave
            source_wave: Optional[Dict] = None
            program_entry: Optional[Dict] = None
            for wave in waves:
                for prog in wave.get("programs", []):
                    if prog.get("name") == program_name:
                        source_wave = wave
                        program_entry = prog
                        break
                if source_wave:
                    break

            if source_wave is None or program_entry is None:
                result = {
                    "success": False,
                    "error": f"Program {program_name} not found in wave plan",
                }
                return current_data

            # Locate the target wave
            target_wave: Optional[Dict] = None
            for wave in waves:
                if wave.get("wave_id") == target_wave_id:
                    target_wave = wave
                    break

            if target_wave is None:
                result = {
                    "success": False,
                    "error": f"Wave {target_wave_id} not found in wave plan",
                }
                return current_data

            # No-op if already in target wave
            if source_wave.get("wave_id") == target_wave_id:
                result = {
                    "success": True,
                    "program": program_name,
                    "from_wave": target_wave_id,
                    "to_wave": target_wave_id,
                }
                return current_data

            # Validate dependency constraints
            adjacency = self._extract_forward_adj_from_plan(current_data)
            target_wave_idx: int = target_wave.get("wave_index", 0)
            error_msg = self._validate_dependency_constraints(
                adjacency, waves, program_name, target_wave_idx
            )
            if error_msg:
                result = {"success": False, "error": error_msg}
                return current_data

            # Snapshot previous state before mutation
            previous_snapshot = json.dumps(program_entry)
            from_wave_id: str = source_wave.get("wave_id", "")

            # Remove program from source wave
            source_wave["programs"] = [
                p for p in source_wave.get("programs", [])
                if p.get("name") != program_name
            ]

            # Add program to target wave
            target_wave.setdefault("programs", []).append(program_entry)

            # Recompute metrics for both affected waves
            program_metrics: Dict[str, Dict] = {}
            for wave in waves:
                for prog in wave.get("programs", []):
                    pname = prog.get("name", "")
                    program_metrics[pname] = prog

            source_wave["metrics"] = self._compute_wave_metrics(
                source_wave, program_metrics
            )
            target_wave["metrics"] = self._compute_wave_metrics(
                target_wave, program_metrics
            )

            # Record edit in history
            edit_entry = {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "action": "move_program",
                "program": program_name,
                "from_wave": from_wave_id,
                "to_wave": target_wave_id,
                "previous_state_snapshot": previous_snapshot,
            }
            current_data.setdefault("edit_history", []).append(edit_entry)

            result = {
                "success": True,
                "program": program_name,
                "from_wave": from_wave_id,
                "to_wave": target_wave_id,
            }
            return current_data

        try:
            self._locked_read_modify_write(plan_file, _modifier)
        except ValueError:
            pass  # result dict already contains the error
        except (filelock.Timeout, FileLockTimeoutError):
            return {
                "success": False,
                "error": (
                    f"Could not acquire lock on wave plan within 10 seconds. "
                    f"Another operation may be in progress."
                ),
            }

        return result

    # ── Dashboard (Req 6) ─────────────────────────────────────────────────────

    def get_dashboard_metrics(self, project_dir: Path) -> Dict[str, Any]:
        """Compute executive dashboard: progress, cost, timeline, per-wave breakdown."""
        plan = self._load_wave_plan(project_dir)
        if plan is None:
            return {
                "success": False,
                "error": "Wave plan not generated. Use POST /wave-plan/generate first.",
            }

        try:
            waves: List[Dict] = plan.get("waves", [])
            conversion_statuses: Dict = plan.get("conversion_statuses", {})
            metadata: Dict = plan.get("metadata", {})
            project_id: str = metadata.get("project_id", "")
            project_name: str = metadata.get("project_name", project_id)

            # ── Progress ──────────────────────────────────────────────────────
            status_counts: Dict[str, int] = {
                "NOT_STARTED": 0,
                "IN_FLIGHT": 0,
                "CONVERTED": 0,
                "BLOCKED": 0,
                "DEFERRED": 0,
            }
            total_programs = 0
            total_loc = 0
            converted_loc = 0

            # Build a quick lookup: program_name → loc
            prog_loc: Dict[str, int] = {}
            for wave in waves:
                for prog in wave.get("programs", []):
                    name = prog.get("name", "")
                    loc = prog.get("loc", 0) or 0
                    prog_loc[name] = loc
                    total_loc += loc
                    total_programs += 1

            for prog_name, entry in conversion_statuses.items():
                status = entry.get("status", "NOT_STARTED") if isinstance(entry, dict) else str(entry)
                if status in status_counts:
                    status_counts[status] += 1
                if status == "CONVERTED":
                    converted_loc += prog_loc.get(prog_name, 0)

            converted_count = status_counts.get("CONVERTED", 0)
            programs_converted_pct = round((converted_count / total_programs * 100), 1) if total_programs else 0.0
            loc_converted_pct = round((converted_loc / total_loc * 100), 1) if total_loc else 0.0

            # Current wave = first IN_PROGRESS wave
            current_wave: Optional[str] = None
            for wave in waves:
                if wave.get("status") == "IN_PROGRESS":
                    current_wave = wave.get("wave_id")
                    break

            progress = {
                "total_programs": total_programs,
                "programs_by_status": status_counts,
                "programs_converted_pct": programs_converted_pct,
                "loc_converted_pct": loc_converted_pct,
                "current_wave": current_wave,
            }

            # ── Cost ──────────────────────────────────────────────────────────
            total_estimated_cost = 0.0
            cost_to_date = 0.0
            per_wave_cost = []

            for wave in waves:
                wave_id = wave.get("wave_id", "")
                wave_status = wave.get("status", "PENDING")
                metrics = wave.get("metrics", {})
                estimated = metrics.get("llm_cost_estimate", 0.0) or 0.0
                actual = wave.get("actual_cost", 0.0) or 0.0

                total_estimated_cost += estimated
                if wave_status == "COMPLETED":
                    cost_to_date += actual

                per_wave_cost.append({
                    "wave_id": wave_id,
                    "estimated_cost": round(estimated, 4),
                    "actual_cost": round(actual, 4),
                    "status": wave_status,
                })

            cost_remaining = total_estimated_cost - cost_to_date
            cost = {
                "total_estimated_cost": round(total_estimated_cost, 4),
                "cost_to_date": round(cost_to_date, 4),
                "cost_remaining": round(cost_remaining, 4),
                "per_wave_cost": per_wave_cost,
            }

            # ── Timeline ──────────────────────────────────────────────────────
            velocity = self._compute_velocity(waves)
            projected_date = self._project_completion_date(waves, velocity)

            timeline_waves = []
            for wave in waves:
                metrics = wave.get("metrics", {})
                timeline_waves.append({
                    "wave_id": wave.get("wave_id", ""),
                    "label": wave.get("label", ""),
                    "status": wave.get("status", "PENDING"),
                    "start_date": wave.get("start_date"),
                    "end_date": wave.get("end_date"),
                    "program_count": metrics.get("program_count", len(wave.get("programs", []))),
                    "total_loc": metrics.get("total_loc", 0),
                })

            timeline = {
                "projected_completion_date": projected_date,
                "velocity_programs_per_week": round(velocity, 2) if velocity is not None else None,
                "waves": timeline_waves,
            }

            # ── Weekly snapshots ──────────────────────────────────────────────
            weekly_snapshots = self._build_weekly_snapshots(waves)

            return {
                "success": True,
                "project_id": project_id,
                "project_name": project_name,
                "progress": progress,
                "cost": cost,
                "timeline": timeline,
                "weekly_snapshots": weekly_snapshots,
            }

        except Exception as e:
            self.logger.error(f"Dashboard metrics computation failed: {e}")
            return {
                "success": False,
                "error": f"Wave plan data corrupted: {e}",
            }

    def _compute_velocity(self, waves: List[Dict]) -> Optional[float]:
        """
        Programs per week based on completed waves.
        Returns None if fewer than 2 waves are completed or total duration is 0.
        """
        completed = [w for w in waves if w.get("status") == "COMPLETED"]
        if len(completed) < 2:
            return None

        total_programs = 0
        total_duration_weeks = 0.0

        for wave in completed:
            start_str = wave.get("start_date")
            end_str = wave.get("end_date")
            if not start_str or not end_str:
                continue
            try:
                start_dt = datetime.fromisoformat(str(start_str).replace("Z", ""))
                end_dt = datetime.fromisoformat(str(end_str).replace("Z", ""))
                duration_weeks = (end_dt - start_dt).days / 7.0
                if duration_weeks <= 0:
                    continue
                prog_count = len(wave.get("programs", []))
                total_programs += prog_count
                total_duration_weeks += duration_weeks
            except (ValueError, TypeError):
                continue

        if total_duration_weeks <= 0:
            return None

        return total_programs / total_duration_weeks

    def _project_completion_date(
        self, waves: List[Dict], velocity: Optional[float]
    ) -> Optional[str]:
        """
        ISO-8601 projected completion date.

        - If velocity is available (>= 2 completed waves): velocity-based projection.
        - Otherwise: effort-estimate-based projection using PENDING waves.
        - Returns None if no remaining work.
        """
        from datetime import timedelta

        today = datetime.utcnow().date()

        if velocity is not None and velocity > 0:
            # Velocity-based: count programs in PENDING or IN_PROGRESS waves
            remaining_programs = sum(
                len(w.get("programs", []))
                for w in waves
                if w.get("status") in ("PENDING", "IN_PROGRESS")
            )
            if remaining_programs == 0:
                return None
            weeks_remaining = remaining_programs / velocity
            completion_date = today + timedelta(weeks=weeks_remaining)
            return completion_date.isoformat()
        else:
            # Estimate-based: sum total_effort_weeks for PENDING waves
            remaining_effort_weeks = 0.0
            for wave in waves:
                if wave.get("status") == "PENDING":
                    metrics = wave.get("metrics", {})
                    effort = metrics.get("total_effort_weeks", 0.0) or 0.0
                    remaining_effort_weeks += effort
            if remaining_effort_weeks <= 0:
                return None
            completion_date = today + timedelta(weeks=remaining_effort_weeks)
            return completion_date.isoformat()

    def _build_weekly_snapshots(self, waves: List[Dict]) -> List[Dict]:
        """
        Build cumulative weekly progress snapshots from COMPLETED waves.
        Each snapshot is anchored at the wave's end_date.
        Returns empty list if no completed waves have valid dates.
        """
        completed_with_dates = []
        for wave in waves:
            if wave.get("status") != "COMPLETED":
                continue
            end_str = wave.get("end_date")
            if not end_str:
                continue
            try:
                end_dt = datetime.fromisoformat(str(end_str).replace("Z", ""))
                completed_with_dates.append((end_dt, wave))
            except (ValueError, TypeError):
                continue

        if not completed_with_dates:
            return []

        # Sort by end_date ascending
        completed_with_dates.sort(key=lambda x: x[0])

        snapshots = []
        cumulative_programs = 0
        cumulative_loc = 0
        cumulative_cost = 0.0

        for week_num, (end_dt, wave) in enumerate(completed_with_dates, start=1):
            metrics = wave.get("metrics", {})
            prog_count = len(wave.get("programs", []))
            loc = metrics.get("total_loc", 0) or 0
            actual_cost = wave.get("actual_cost", 0.0) or 0.0

            cumulative_programs += prog_count
            cumulative_loc += loc
            cumulative_cost += actual_cost

            snapshots.append({
                "week": week_num,
                "date": end_dt.date().isoformat(),
                "cumulative_programs_converted": cumulative_programs,
                "cumulative_loc_converted": cumulative_loc,
                "cumulative_cost": round(cumulative_cost, 4),
            })

        return snapshots

    def _extract_forward_adj_from_plan(
        self, plan: Dict[str, Any]
    ) -> Dict[str, List[str]]:
        """
        Extract forward adjacency (caller → callees) from a loaded wave plan.
        Reads the per-program `dependencies` field stored in each wave's programs list.
        """
        forward_adj: Dict[str, List[str]] = {}
        for wave in plan.get("waves", []):
            for prog in wave.get("programs", []):
                name = prog.get("name", "")
                deps = prog.get("dependencies", [])
                forward_adj[name] = list(deps)
        return forward_adj

    # ── Persistence ───────────────────────────────────────────────────────────

    def _save_wave_plan(self, project_dir: Path, plan: Dict[str, Any]) -> None:
        """Persist wave_plan.json to {project_dir}/analysis/wave_plan.json."""
        analysis_dir = Path(project_dir) / "analysis"
        analysis_dir.mkdir(parents=True, exist_ok=True)
        plan_file = analysis_dir / "wave_plan.json"

        _cfg = PlatformConfig.load()
        _lock_timeout = _cfg.get("file_lock.timeout_seconds", 10)
        _lock_retries = _cfg.get("file_lock.max_retries", 3)

        with locked_file_operation(
            plan_file,
            timeout=_lock_timeout,
            max_retries=_lock_retries,
            mode="w",
        ) as fh:
            json.dump(plan, fh, indent=2, default=str)

        self.logger.info(f"Wave plan saved to {plan_file}")

    def _load_wave_plan(self, project_dir: Path) -> Optional[Dict[str, Any]]:
        """Load wave_plan.json from project analysis dir. Returns None if missing."""
        plan_file = Path(project_dir) / "analysis" / "wave_plan.json"
        if not plan_file.exists():
            return None
        try:
            _cfg = PlatformConfig.load()
            _lock_timeout = _cfg.get("file_lock.timeout_seconds", 10)
            _lock_retries = _cfg.get("file_lock.max_retries", 3)

            with locked_file_operation(
                plan_file,
                timeout=_lock_timeout,
                max_retries=_lock_retries,
                mode="r",
            ) as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError, FileLockTimeoutError) as e:
            self.logger.error(f"Failed to load wave plan from {plan_file}: {e}")
            return None

    def _locked_read_modify_write(
        self,
        file_path: Path,
        modifier: Callable[[Optional[Dict]], Dict],
    ) -> Dict[str, Any]:
        """
        Thread/process-safe read-modify-write using shared file lock.

        Args:
            file_path: Path to the JSON file to modify.
            modifier:  Callable that receives current data (or None if file
                       doesn't exist) and returns the new data to write.

        Returns:
            The new data written to disk.

        Raises:
            FileLockTimeoutError: If the lock cannot be acquired after retries.
        """
        _cfg = PlatformConfig.load()
        _lock_timeout = _cfg.get("file_lock.timeout_seconds", 10)
        _lock_retries = _cfg.get("file_lock.max_retries", 3)

        # Read current data (if file exists) before acquiring write lock
        current_data: Optional[Dict] = None
        if file_path.exists():
            try:
                with locked_file_operation(
                    file_path,
                    timeout=_lock_timeout,
                    max_retries=_lock_retries,
                    mode="r",
                ) as fh:
                    current_data = json.load(fh)
            except (json.JSONDecodeError, OSError):
                current_data = None

        # Apply modifier
        new_data = modifier(current_data)

        # Write the modified data under lock
        # Ensure parent directory exists for new files
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with locked_file_operation(
            file_path,
            timeout=_lock_timeout,
            max_retries=_lock_retries,
            mode="w",
        ) as fh:
            json.dump(new_data, fh, indent=2, default=str)

        return new_data
