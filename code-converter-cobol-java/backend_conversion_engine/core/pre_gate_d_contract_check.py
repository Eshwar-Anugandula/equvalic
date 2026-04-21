"""
Pre–Gate D static check: detect mass compile errors that indicate ProgramContext / ctx
contract drift so we can skip expensive Gate D loops and record a clear reason.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Sequence


_CTX_PATTERNS = (
    re.compile(r"\bctx\b", re.IGNORECASE),
    re.compile(r"ProgramContext", re.IGNORECASE),
    re.compile(r"getCtx\s*\(", re.IGNORECASE),
    re.compile(r"symbol:\s*(class\s+)?ProgramContext", re.IGNORECASE),
    re.compile(r"symbol:\s*variable\s+ctx\b", re.IGNORECASE),
)


def _line_suggests_contract_mismatch(line: str) -> bool:
    """Match either a one-line javac error or the continuation line (symbol: variable ctx)."""
    s = line or ""
    if any(p.search(s) for p in _CTX_PATTERNS):
        if "cannot find symbol" in s or "cannot resolve symbol" in s.lower():
            return True
        # javac continuation lines after "cannot find symbol"
        if "symbol:" in s.lower():
            return True
    return False


@dataclass
class PreGateDContractResult:
    """Outcome of classifying static / compile error lines before Gate D."""

    should_skip_full_gate_d: bool
    reason: str
    failure_kind: str
    contract_mismatch_hits: int
    total_error_lines: int
    sample_lines: List[str]

    def to_report_dict(self) -> Dict[str, Any]:
        return {
            "should_skip_full_gate_d": self.should_skip_full_gate_d,
            "reason": self.reason,
            "failure_kind": self.failure_kind,
            "contract_mismatch_hits": self.contract_mismatch_hits,
            "total_error_lines": self.total_error_lines,
            "sample_lines": self.sample_lines,
        }


def analyze_pre_gate_errors(
    error_lines: Sequence[str],
    *,
    min_contract_mismatch_errors: int = 5,
    min_ratio: float = 0.35,
) -> PreGateDContractResult:
    """
    Classify static validation or compiler error text.

    When many lines look like ``cannot find symbol`` together with ``ctx`` /
    ``ProgramContext`` / getters, treat as CONTRACT_MISMATCH storm and recommend
    skipping the full Gate D agent pipeline.
    """
    lines = [str(x).strip() for x in error_lines if str(x).strip()]
    total = len(lines)
    hits = [ln for ln in lines if _line_suggests_contract_mismatch(ln)]
    n_hits = len(hits)
    ratio = (n_hits / total) if total else 0.0

    skip = False
    reason = ""
    kind = "NONE"

    if total == 0:
        return PreGateDContractResult(
            should_skip_full_gate_d=False,
            reason="no_errors",
            failure_kind=kind,
            contract_mismatch_hits=0,
            total_error_lines=0,
            sample_lines=[],
        )

    if n_hits >= min_contract_mismatch_errors and ratio >= min_ratio:
        skip = True
        kind = "CONTRACT_MISMATCH"
        reason = (
            f"Pre–Gate D: {n_hits}/{total} error lines look like ctx/ProgramContext "
            f"contract drift (ratio {ratio:.2f} >= {min_ratio}). "
            "Skipping full Gate D; fix IR / ProgramContext / variable mapping."
        )
    elif n_hits >= min_contract_mismatch_errors * 2:
        skip = True
        kind = "CONTRACT_MISMATCH"
        reason = (
            f"Pre–Gate D: {n_hits} contract-style errors (absolute threshold). "
            "Skipping full Gate D."
        )

    sample = hits[:8]
    return PreGateDContractResult(
        should_skip_full_gate_d=skip,
        reason=reason or "below_threshold",
        failure_kind=kind if skip else "NONE",
        contract_mismatch_hits=n_hits,
        total_error_lines=total,
        sample_lines=sample,
    )
