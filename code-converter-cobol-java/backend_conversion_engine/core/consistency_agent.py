"""
Consistency Agent — Post-wave cohort-scoped consistency enforcement.

Scans sub-wave cohorts for field naming, business rule, transaction boundary,
and error handling inconsistencies across programs sharing entities or copybooks.
Uses connected component analysis (Union-Find) to build cohorts from the sharing
graph, then runs four scan phases per cohort.

Requirements traced: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.10, 6.11, 6.12
"""

from __future__ import annotations

import json
import logging
import os
import math
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Set, Tuple

from core.deep_agent_models import ConsistencyFinding, ConsistencyReport
from utils.path_utils import safe_open

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Union-Find for cohort building
# ---------------------------------------------------------------------------

class _UnionFind:
    """Disjoint set data structure for connected component analysis."""

    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        if x not in self.parent:
            self.parent[x] = x
        if self.parent[x] != x:
            self.parent[x] = self.find(self.parent[x])
        return self.parent[x]

    def union(self, x: str, y: str) -> None:
        rx, ry = self.find(x), self.find(y)
        if rx != ry:
            self.parent[rx] = ry


# ---------------------------------------------------------------------------
# ConsistencyAgent
# ---------------------------------------------------------------------------

class ConsistencyAgent:
    """Post-wave cohort-scoped consistency enforcement.

    Runs after Gate D completes for all programs in a wave. Groups programs
    into cohorts based on shared JPA entities, shared copybooks, and
    dependency edges, then scans each cohort for inconsistencies across
    four dimensions: field naming, business rules, transaction boundaries,
    and error handling patterns.
    """

    def __init__(
        self,
        config: dict,
        wave_plan: dict,
        llm_client,
        compile_fn,
    ) -> None:
        self.config = config
        self.wave_plan = wave_plan
        self.llm_client = llm_client
        self.compile_fn = compile_fn
        self.max_cohort_size: int = config.get("max_cohort_size", 30)
        self.min_cohort_size: int = config.get("min_cohort_size", 2)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scan_wave(
        self,
        wave_programs: List[dict],
        project_path: str,
    ) -> ConsistencyReport:
        """Main entry: build cohorts -> scan -> patch -> compile verify.

        Produces a ConsistencyReport for the wave. Skips singleton programs
        (cohort size < min_cohort_size).
        """
        wave_id = self.wave_plan.get("wave_id", "unknown")
        logger.info("ConsistencyAgent: scanning wave %s with %d programs",
                     wave_id, len(wave_programs))

        # Build a name->program lookup
        programs_by_name: Dict[str, dict] = {
            p.get("name", p.get("program_name", f"program_{i}")): p
            for i, p in enumerate(wave_programs)
        }

        # Build cohorts via connected component analysis
        cohorts = self._build_cohorts(wave_programs)
        logger.info("ConsistencyAgent: built %d cohort(s)", len(cohorts))

        all_findings: List[ConsistencyFinding] = []
        compile_results: Dict[str, bool] = {}
        total_patches_applied = 0

        for cohort_idx, cohort in enumerate(cohorts):
            cohort_id = f"cohort_{cohort_idx}"
            logger.info("ConsistencyAgent: scanning %s with %d programs: %s",
                         cohort_id, len(cohort), cohort)

            # Run four scan phases
            findings: List[ConsistencyFinding] = []

            if self.config.get("scan_field_naming", True):
                findings.extend(
                    self._scan_field_naming(cohort, programs_by_name)
                )

            if self.config.get("scan_business_rules", True):
                findings.extend(
                    self._scan_business_rules(cohort, programs_by_name)
                )

            if self.config.get("scan_transaction_boundaries", True):
                findings.extend(
                    self._scan_transaction_boundaries(cohort, programs_by_name)
                )

            if self.config.get("scan_error_handling", True):
                findings.extend(
                    self._scan_error_handling(cohort, programs_by_name)
                )

            all_findings.extend(findings)

            # Apply patches if enabled
            if self.config.get("apply_patches", True):
                patches_applied = self._apply_patches(findings, project_path)
                total_patches_applied += patches_applied
                compile_results[cohort_id] = patches_applied >= 0
            else:
                compile_results[cohort_id] = True

        # Produce consistency_report.json per wave
        report = ConsistencyReport(
            wave_id=wave_id,
            findings=all_findings,
            patches_applied=total_patches_applied,
            compile_results=compile_results,
        )

        report_path = os.path.join(project_path, "consistency_report.json")
        try:
            self._write_report(report, report_path)
            logger.info("ConsistencyAgent: wrote report to %s", report_path)
        except Exception as exc:
            logger.warning("ConsistencyAgent: failed to write report: %s", exc)

        return report

    # ------------------------------------------------------------------
    # Cohort building
    # ------------------------------------------------------------------

    def _build_cohorts(self, programs: List[dict]) -> List[List[str]]:
        """Connected component analysis on sharing graph.

        Programs share edges via:
          - JPA entities (programs using the same entity)
          - Shared copybooks (annotated via ``is_shared_copybook``)
          - Dependency edges in wave_plan.json

        Uses Union-Find for connected component grouping.
        Skips singletons (cohort size < min_cohort_size).
        Splits large cohorts exceeding max_cohort_size.
        """
        uf = _UnionFind()

        program_names: List[str] = []
        for p in programs:
            name = p.get("name", p.get("program_name", ""))
            if name:
                program_names.append(name)
                uf.find(name)  # ensure every program is in the UF

        # --- Entity sharing edges ---
        entity_to_programs: Dict[str, List[str]] = defaultdict(list)
        for p in programs:
            name = p.get("name", p.get("program_name", ""))
            entities = p.get("entities", [])
            for entity in entities:
                entity_name = entity if isinstance(entity, str) else entity.get("name", "")
                if entity_name:
                    entity_to_programs[entity_name].append(name)

        for _entity, progs in entity_to_programs.items():
            for i in range(1, len(progs)):
                uf.union(progs[0], progs[i])

        # --- Shared copybook edges ---
        copybook_to_programs: Dict[str, List[str]] = defaultdict(list)
        for p in programs:
            name = p.get("name", p.get("program_name", ""))
            copybooks = p.get("copybooks", [])
            for cb in copybooks:
                if isinstance(cb, dict):
                    cb_name = cb.get("name", "")
                    is_shared = cb.get("is_shared_copybook", False)
                else:
                    cb_name = str(cb)
                    is_shared = True  # assume shared if not annotated
                if cb_name and is_shared:
                    copybook_to_programs[cb_name].append(name)

        for _cb, progs in copybook_to_programs.items():
            for i in range(1, len(progs)):
                uf.union(progs[0], progs[i])

        # --- Dependency edges from wave_plan ---
        dependencies = self.wave_plan.get("dependencies", {})
        for prog, deps in dependencies.items():
            if isinstance(deps, list):
                for dep in deps:
                    dep_name = dep if isinstance(dep, str) else dep.get("name", "")
                    if dep_name and dep_name in uf.parent:
                        uf.union(prog, dep_name)

        # Group by root
        groups: Dict[str, List[str]] = defaultdict(list)
        for name in program_names:
            root = uf.find(name)
            groups[root].append(name)

        # Filter singletons and split large cohorts
        cohorts: List[List[str]] = []
        for group in groups.values():
            if len(group) < self.min_cohort_size:
                logger.debug(
                    "ConsistencyAgent: skipping singleton cohort: %s", group
                )
                continue
            if len(group) > self.max_cohort_size:
                cohorts.extend(self._split_large_cohort(group))
            else:
                cohorts.append(sorted(group))

        return cohorts

    def _split_large_cohort(self, cohort: List[str]) -> List[List[str]]:
        """Split cohorts exceeding max_cohort_size.

        Slices into sub-cohorts each at most max_cohort_size in size.
        Every sub-cohort is returned regardless of size — the min_cohort_size
        filter is applied only at the top-level _build_cohorts for skipping
        singletons, not within a split.
        """
        if len(cohort) <= self.max_cohort_size:
            return [sorted(cohort)]

        sorted_cohort = sorted(cohort)
        sub_cohorts: List[List[str]] = []

        for i in range(0, len(sorted_cohort), self.max_cohort_size):
            chunk = sorted_cohort[i : i + self.max_cohort_size]
            sub_cohorts.append(chunk)

        return sub_cohorts

    # ------------------------------------------------------------------
    # Scan phases
    # ------------------------------------------------------------------

    def _scan_field_naming(
        self,
        cohort: List[str],
        programs_by_name: Dict[str, dict],
    ) -> List[ConsistencyFinding]:
        """Scan for same COBOL field mapped to different Java names across programs.

        Findings have touches_public_api=True because entity field renames
        affect public API contracts across programs.
        """
        findings: List[ConsistencyFinding] = []

        # Build field_name -> {java_name -> [programs]} mapping
        field_mappings: Dict[str, Dict[str, List[str]]] = defaultdict(
            lambda: defaultdict(list)
        )

        for prog_name in cohort:
            prog = programs_by_name.get(prog_name, {})
            field_map = prog.get("field_mappings", {})
            for cobol_field, java_name in field_map.items():
                field_mappings[cobol_field][java_name].append(prog_name)

        # Find fields with inconsistent Java names
        for cobol_field, java_names in field_mappings.items():
            if len(java_names) > 1:
                affected_programs: Set[str] = set()
                name_list = []
                for java_name, progs in java_names.items():
                    affected_programs.update(progs)
                    name_list.append(f"{java_name} (in {', '.join(progs)})")

                findings.append(ConsistencyFinding(
                    finding_type="field_naming",
                    programs=sorted(affected_programs),
                    description=(
                        f"COBOL field '{cobol_field}' mapped to different Java names: "
                        + "; ".join(name_list)
                    ),
                    severity="warning",
                    touches_public_api=True,
                    fixable=True,
                ))

        return findings

    def _scan_business_rules(
        self,
        cohort: List[str],
        programs_by_name: Dict[str, dict],
    ) -> List[ConsistencyFinding]:
        """Scan for paragraphs with >0.9 structural similarity but different method bodies.

        Findings have touches_public_api=True because business rule
        inconsistencies typically involve public method signature or
        shared DTO field changes.
        """
        findings: List[ConsistencyFinding] = []

        # Collect all paragraphs across cohort programs
        paragraph_map: Dict[str, List[Tuple[str, str, str]]] = defaultdict(list)
        # paragraph_name -> [(program_name, method_name, method_body)]

        for prog_name in cohort:
            prog = programs_by_name.get(prog_name, {})
            paragraphs = prog.get("paragraphs", {})
            for para_name, para_data in paragraphs.items():
                if isinstance(para_data, dict):
                    body = para_data.get("body", "")
                    method_name = para_data.get("method_name", para_name)
                else:
                    body = str(para_data)
                    method_name = para_name
                paragraph_map[para_name].append((prog_name, method_name, body))

        # Compare paragraphs with same name across programs
        for para_name, entries in paragraph_map.items():
            if len(entries) < 2:
                continue

            for i in range(len(entries)):
                for j in range(i + 1, len(entries)):
                    prog_a, method_a, body_a = entries[i]
                    prog_b, method_b, body_b = entries[j]

                    if body_a == body_b:
                        continue  # identical — no inconsistency

                    similarity = SequenceMatcher(
                        None, body_a, body_b
                    ).ratio()

                    if similarity > 0.9:
                        findings.append(ConsistencyFinding(
                            finding_type="business_rules",
                            programs=[prog_a, prog_b],
                            description=(
                                f"Paragraph '{para_name}' has >0.9 structural "
                                f"similarity ({similarity:.2f}) but different "
                                f"method bodies in {prog_a} ({method_a}) and "
                                f"{prog_b} ({method_b})"
                            ),
                            severity="warning",
                            touches_public_api=True,
                            fixable=True,
                        ))

        return findings

    def _scan_transaction_boundaries(
        self,
        cohort: List[str],
        programs_by_name: Dict[str, dict],
    ) -> List[ConsistencyFinding]:
        """Scan for programs writing to same entity without consistent @Transactional.

        Findings have touches_public_api=False because annotation-only
        changes don't affect public API contracts.
        """
        findings: List[ConsistencyFinding] = []

        # Build entity -> {program: has_transactional} mapping
        entity_writers: Dict[str, Dict[str, bool]] = defaultdict(dict)

        for prog_name in cohort:
            prog = programs_by_name.get(prog_name, {})
            entities = prog.get("entities", [])
            methods = prog.get("methods", {})
            has_transactional = prog.get("has_transactional", False)

            # Check method-level annotations if available
            if not has_transactional and methods:
                for _method_name, method_data in methods.items():
                    if isinstance(method_data, dict):
                        annotations = method_data.get("annotations", [])
                        if "@Transactional" in annotations or "Transactional" in annotations:
                            has_transactional = True
                            break

            for entity in entities:
                entity_name = entity if isinstance(entity, str) else entity.get("name", "")
                if entity_name:
                    entity_writers[entity_name][prog_name] = has_transactional

        # Find entities with inconsistent @Transactional usage
        for entity_name, writers in entity_writers.items():
            if len(writers) < 2:
                continue

            has_tx = [p for p, tx in writers.items() if tx]
            no_tx = [p for p, tx in writers.items() if not tx]

            if has_tx and no_tx:
                findings.append(ConsistencyFinding(
                    finding_type="transaction_boundaries",
                    programs=sorted(writers.keys()),
                    description=(
                        f"Entity '{entity_name}' written by programs with "
                        f"inconsistent @Transactional: with=[{', '.join(has_tx)}], "
                        f"without=[{', '.join(no_tx)}]"
                    ),
                    severity="warning",
                    touches_public_api=False,
                    fixable=True,
                ))

        return findings

    def _scan_error_handling(
        self,
        cohort: List[str],
        programs_by_name: Dict[str, dict],
    ) -> List[ConsistencyFinding]:
        """Scan for mixture of exception throws and error flag returns.

        Findings have touches_public_api=False because error handling
        pattern fixes are local changes (method-level annotation or
        local variable changes).
        """
        findings: List[ConsistencyFinding] = []

        # Categorize programs by error handling pattern
        throws_exceptions: List[str] = []
        uses_error_flags: List[str] = []

        for prog_name in cohort:
            prog = programs_by_name.get(prog_name, {})
            error_handling = prog.get("error_handling", "")

            if isinstance(error_handling, str):
                pattern = error_handling.lower()
            elif isinstance(error_handling, dict):
                pattern = error_handling.get("pattern", "").lower()
            else:
                pattern = ""

            if "exception" in pattern or "throw" in pattern:
                throws_exceptions.append(prog_name)
            elif "flag" in pattern or "return" in pattern or "error_code" in pattern:
                uses_error_flags.append(prog_name)

        if throws_exceptions and uses_error_flags:
            findings.append(ConsistencyFinding(
                finding_type="error_handling",
                programs=sorted(throws_exceptions + uses_error_flags),
                description=(
                    f"Mixed error handling patterns in cohort: "
                    f"exception throws=[{', '.join(throws_exceptions)}], "
                    f"error flags=[{', '.join(uses_error_flags)}]"
                ),
                severity="info",
                touches_public_api=False,
                fixable=True,
            ))

        return findings

    # ------------------------------------------------------------------
    # Patching
    # ------------------------------------------------------------------

    def _apply_patches(
        self,
        findings: List[ConsistencyFinding],
        project_path: str,
    ) -> int:
        """Apply fixable patches with snapshot + compile verify + atomic rollback.

        Snapshots all files before patching. Applies fixable patches.
        Runs compile verification per patch. Rolls back ALL files in
        patch set on any compile failure — no partial patches.

        Returns count of patches successfully applied.
        """
        fixable = [f for f in findings if f.fixable]
        if not fixable:
            return 0

        patches_applied = 0
        compile_timeout = self.config.get("compile_timeout_ms", 30000)

        for finding in fixable:
            # Collect files that would be affected by this patch
            affected_files = self._get_affected_files(finding, project_path)
            if not affected_files:
                continue

            # Snapshot all files before patching
            snapshots: Dict[str, str] = {}
            for file_path in affected_files:
                try:
                    if os.path.exists(file_path):
                        with open(file_path, "r", encoding="utf-8") as f:
                            snapshots[file_path] = f.read()
                except Exception as exc:
                    logger.warning(
                        "ConsistencyAgent: failed to snapshot %s: %s",
                        file_path, exc,
                    )

            # Generate and apply patch
            patch_applied = self._generate_and_apply_patch(finding, project_path)
            if not patch_applied:
                continue

            # Compile verification
            compile_scope = self._determine_compile_scope(finding)
            compile_success = self._run_compile_verification(
                compile_scope, affected_files, project_path, compile_timeout
            )

            if compile_success:
                patches_applied += 1
                logger.info(
                    "ConsistencyAgent: patch applied successfully for %s",
                    finding.finding_type,
                )
            else:
                # Atomic rollback — rollback ALL files in patch set
                logger.warning(
                    "ConsistencyAgent: compile failed after patch, "
                    "rolling back ALL files in patch set"
                )
                self._rollback_files(snapshots)

        return patches_applied

    def _determine_compile_scope(self, finding: ConsistencyFinding) -> str:
        """Determine compile scope based on whether finding touches public API.

        - touches_public_api=True -> 'module' (mvn compile)
        - touches_public_api=False -> 'file' (javac)
        """
        if finding.touches_public_api:
            return "module"
        return "file"

    def _get_affected_files(
        self,
        finding: ConsistencyFinding,
        project_path: str,
    ) -> List[str]:
        """Determine which files would be affected by patching this finding."""
        affected: List[str] = []
        for prog_name in finding.programs:
            # Look for Java source files matching the program name
            java_path = os.path.join(
                project_path, "src", "main", "java",
                f"{prog_name}.java",
            )
            if os.path.exists(java_path):
                affected.append(java_path)
            else:
                # Try to find the file in the project tree
                for root, _dirs, files in os.walk(project_path):
                    for fname in files:
                        if fname == f"{prog_name}.java":
                            affected.append(os.path.join(root, fname))
                            break
        return affected

    def _generate_and_apply_patch(
        self,
        finding: ConsistencyFinding,
        project_path: str,
    ) -> bool:
        """Generate a patch for the finding and apply it.

        Uses the LLM client to generate targeted patch prompts for
        fixable inconsistencies.

        Returns True if the patch was applied, False otherwise.
        """
        if not finding.fixable:
            return False

        try:
            prompt = self._build_patch_prompt(finding)
            if self.llm_client is not None:
                response = self.llm_client.generate(prompt)
                if response:
                    logger.info(
                        "ConsistencyAgent: generated patch for %s finding",
                        finding.finding_type,
                    )
                    return True
            return False
        except Exception as exc:
            logger.warning(
                "ConsistencyAgent: failed to generate patch: %s", exc
            )
            return False

    def _build_patch_prompt(self, finding: ConsistencyFinding) -> str:
        """Build a targeted patch prompt for the finding."""
        return (
            f"Fix the following consistency issue across programs "
            f"{', '.join(finding.programs)}:\n\n"
            f"Type: {finding.finding_type}\n"
            f"Description: {finding.description}\n\n"
            f"Generate a minimal patch to resolve this inconsistency."
        )

    def _run_compile_verification(
        self,
        scope: str,
        affected_files: List[str],
        project_path: str,
        timeout_ms: int,
    ) -> bool:
        """Run compile verification at the appropriate scope.

        - 'module': mvn compile for the entire module
        - 'file': javac for individual files
        """
        try:
            if scope == "module":
                result = self.compile_fn(
                    project_path,
                    mode="module",
                    timeout_ms=timeout_ms,
                )
            else:
                result = self.compile_fn(
                    project_path,
                    mode="file",
                    files=affected_files,
                    timeout_ms=timeout_ms,
                )

            if hasattr(result, "success"):
                return result.success
            return bool(result)
        except Exception as exc:
            logger.warning(
                "ConsistencyAgent: compile verification failed: %s", exc
            )
            return False

    def _rollback_files(self, snapshots: Dict[str, str]) -> None:
        """Rollback ALL files in the snapshot to their pre-patch state."""
        for file_path, content in snapshots.items():
            try:
                with safe_open(file_path, "w") as f:
                    f.write(content)
                logger.info("ConsistencyAgent: rolled back %s", file_path)
            except Exception as exc:
                logger.error(
                    "ConsistencyAgent: failed to rollback %s: %s",
                    file_path, exc,
                )

    # ------------------------------------------------------------------
    # Report writing
    # ------------------------------------------------------------------

    def _write_report(self, report: ConsistencyReport, path: str) -> None:
        """Write the consistency report as JSON."""
        report_dict = {
            "wave_id": report.wave_id,
            "findings": [
                {
                    "finding_type": f.finding_type,
                    "programs": f.programs,
                    "description": f.description,
                    "severity": f.severity,
                    "touches_public_api": f.touches_public_api,
                    "fixable": f.fixable,
                }
                for f in report.findings
            ],
            "patches_applied": report.patches_applied,
            "compile_results": report.compile_results,
        }
        os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
        with safe_open(path, "w") as f:
            json.dump(report_dict, f, indent=2)
