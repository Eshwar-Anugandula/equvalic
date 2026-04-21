"""
Gate B.1.5 — Spec-Checker Agent

Compares IR.json procedure paragraphs to the generated service Java using
SemanticEquivalenceValidator (pattern-based coverage). Produces a drift
report; optionally invokes the LLM to repair methods that fail thresholds.

Runs before Gate B.2 (GateBDeepAgent compile loop) so semantic drift is
reduced before javac-driven healing.

Inputs: IR data + generated Java only (no blueprint/compile context in the
checker itself; repair prompts include IR ground truth per paragraph).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from core.deep_agent_models import SpecCheckDriftFinding, SpecCheckResult
from core.java_method_utils import find_method_span, replace_method_body
from core.semantic_equivalence_validator import (
    SemanticEquivalenceValidator,
    ValidationReport,
)
from utils.naming_utils import NamingUtils

try:
    from utils.logging_config import get_logger
    logger = get_logger(__name__)
except Exception:
    logger = logging.getLogger(__name__)


class GateBSpecCheckerAgent:
    """IR-vs-Java drift detection with optional LLM repair."""

    def __init__(
        self,
        config: dict,
        llm_client: Any,
        ir_data: dict,
    ) -> None:
        self.config = config
        self.llm_client = llm_client
        self.ir_data = ir_data
        self._validator = SemanticEquivalenceValidator()
        self._min_cov = float(config.get("min_coverage_percentage", 80.0))
        self._max_missing = int(config.get("max_missing_statements", 2))
        self._max_repair_iters = int(config.get("max_repair_iterations", 2))

    def run(self, service_code: str) -> SpecCheckResult:
        """Run drift analysis; repair failing methods up to max_repair_iterations."""
        current = service_code
        methods_repaired: List[str] = []
        last_findings: List[SpecCheckDriftFinding] = self._analyze(current)

        for iteration in range(self._max_repair_iters):
            drift = [f for f in last_findings if self._needs_repair(f)]
            if not drift:
                return SpecCheckResult(
                    service_code=current,
                    drift_findings=last_findings,
                    repair_iterations_used=iteration,
                    methods_repaired=methods_repaired,
                )
            if self.llm_client is None:
                logger.warning(
                    "Gate B.1.5 Spec-Checker: drift detected but no LLM client "
                    "— skipping repair"
                )
                return SpecCheckResult(
                    service_code=current,
                    drift_findings=last_findings,
                    repair_iterations_used=iteration,
                    methods_repaired=methods_repaired,
                )
            current, repaired_names = self._repair_drifts(current, drift)
            methods_repaired.extend(repaired_names)
            last_findings = self._analyze(current)

        return SpecCheckResult(
            service_code=current,
            drift_findings=last_findings,
            repair_iterations_used=self._max_repair_iters,
            methods_repaired=methods_repaired,
        )

    def _needs_repair(self, finding: SpecCheckDriftFinding) -> bool:
        if finding.coverage_percentage >= self._min_cov and len(
            finding.missing_operations
        ) <= self._max_missing:
            return False
        return True

    def _paragraphs(self) -> List[Dict[str, Any]]:
        return (
            self.ir_data.get("procedure_division", {})
            .get("paragraphs", [])
        )

    def _analyze(self, service_code: str) -> List[SpecCheckDriftFinding]:
        findings: List[SpecCheckDriftFinding] = []
        for para in self._paragraphs():
            name = para.get("name") or "UNKNOWN"
            vr: ValidationReport = self._validator.validate_paragraph(
                para, service_code
            )
            method_name = NamingUtils.paragraph_to_method_name(name)
            findings.append(
                SpecCheckDriftFinding(
                    paragraph_name=name,
                    method_name=method_name,
                    coverage_percentage=vr.coverage_percentage,
                    missing_operations=list(vr.missing_operations),
                    is_valid=vr.is_valid,
                    warnings=list(vr.warnings),
                )
            )
        return findings

    def _repair_drifts(
        self,
        service_code: str,
        drift: List[SpecCheckDriftFinding],
    ) -> tuple:
        current = service_code
        repaired: List[str] = []
        para_by_method = {p.get("name", ""): p for p in self._paragraphs()}

        for finding in drift:
            para = para_by_method.get(finding.paragraph_name)
            if not para:
                continue
            prompt = self._build_repair_prompt(finding, para, current)
            try:
                raw = self.llm_client.generate(prompt)
            except Exception as exc:
                logger.warning(
                    f"Gate B.1.5 repair LLM failed for {finding.method_name}: {exc}"
                )
                continue
            if not raw or not str(raw).strip():
                continue
            updated = replace_method_body(
                current, finding.method_name, str(raw),
            )
            if updated is not None:
                current = updated
                repaired.append(finding.method_name)

        return current, repaired

    def _build_repair_prompt(
        self,
        finding: SpecCheckDriftFinding,
        paragraph: Dict[str, Any],
        service_code: str,
    ) -> str:
        """IR + Java grounding for semantic repair (no javac errors)."""
        ir_snip = str(paragraph)[:8000]
        missing = "\n".join(f"  - {m}" for m in finding.missing_operations[:25])
        if not missing:
            missing = "  (coverage below threshold — align all paragraph statements)"
        body = self._extract_method_body(service_code, finding.method_name)
        body_block = f"```java\n{body}\n```" if body else "(method not found — generate full method)"

        return (
            f"You are repairing a Java service method so it reflects the COBOL IR paragraph.\n"
            f"Paragraph name: {finding.paragraph_name}\n"
            f"Java method name: {finding.method_name}\n"
            f"Coverage was {finding.coverage_percentage:.1f}% with these unmatched/missing operations:\n"
            f"{missing}\n\n"
            f"IR paragraph (ground truth):\n{ir_snip}\n\n"
            f"CURRENT METHOD:\n{body_block}\n\n"
            f"Return ONLY the full Java method (signature + body), compilable, "
            f"that implements the IR semantics and addresses the gaps. "
            f"No markdown fences."
        )

    @staticmethod
    def _extract_method_body(service_code: str, method_name: str) -> str:
        span = find_method_span(service_code, method_name)
        if span is None:
            return ""
        sig_start, body_open_idx = span
        brace_count = 1
        pos = body_open_idx + 1
        while pos < len(service_code) and brace_count > 0:
            if service_code[pos] == "{":
                brace_count += 1
            elif service_code[pos] == "}":
                brace_count -= 1
            pos += 1
        if brace_count != 0:
            return ""
        return service_code[sig_start:pos].strip()
