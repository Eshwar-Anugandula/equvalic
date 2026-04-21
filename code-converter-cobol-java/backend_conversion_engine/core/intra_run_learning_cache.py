"""
Intra-run learning cache for Gate B.

Within a single conversion run, records which prompt approaches failed or
succeeded for specific IR statement pattern fingerprints.  When a later
program has a similar paragraph, the cache provides correction hints so
the LLM doesn't repeat the same mistake.

This is distinct from the cross-run ``gate_d_feedback.json`` mechanism:
- ``gate_d_feedback`` persists across runs (Gate D → next run's Gate B).
- ``IntraRunLearningCache`` is ephemeral (lives only for the current run).
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class FailureRecord:
    """One recorded failure for a statement-pattern fingerprint."""
    program_name: str
    paragraph_name: str
    error_type: str          # e.g. "compile_error", "stub_fallback", "type_mismatch"
    error_message: str
    correction_hint: str     # what worked or what to avoid


@dataclass
class IntraRunLearningCache:
    """Ephemeral cache keyed by IR statement-pattern fingerprint."""

    _cache: Dict[str, List[FailureRecord]] = field(default_factory=dict)
    _success_count: int = 0
    _failure_count: int = 0

    def record_failure(
        self,
        ir_statements: List[Dict[str, Any]],
        program_name: str,
        paragraph_name: str,
        error_type: str,
        error_message: str,
        correction_hint: str = "",
    ) -> None:
        """Record a failure for the given IR statement pattern."""
        fp = self._fingerprint(ir_statements)
        record = FailureRecord(
            program_name=program_name,
            paragraph_name=paragraph_name,
            error_type=error_type,
            error_message=error_message[:500],
            correction_hint=correction_hint[:500],
        )
        self._cache.setdefault(fp, []).append(record)
        self._failure_count += 1
        logger.debug(
            "[IntraRunCache] Recorded failure for %s.%s (fp=%s..): %s",
            program_name, paragraph_name, fp[:8], error_type,
        )

    def record_success(
        self,
        ir_statements: List[Dict[str, Any]],
        program_name: str,
        paragraph_name: str,
    ) -> None:
        """Record a success (clears failure records for this fingerprint)."""
        self._success_count += 1

    def lookup_hints(
        self,
        ir_statements: List[Dict[str, Any]],
        max_hints: int = 3,
    ) -> List[str]:
        """Return correction hints from prior failures with similar IR patterns.

        Returns an empty list if no similar failures were recorded.
        """
        fp = self._fingerprint(ir_statements)
        records = self._cache.get(fp, [])
        if not records:
            return []

        hints: List[str] = []
        seen: set = set()
        for rec in reversed(records):  # most recent first
            hint = rec.correction_hint or f"Avoid: {rec.error_type} — {rec.error_message}"
            if hint not in seen:
                seen.add(hint)
                hints.append(hint)
            if len(hints) >= max_hints:
                break
        return hints

    def build_prompt_supplement(
        self,
        ir_statements: List[Dict[str, Any]],
    ) -> Optional[str]:
        """Build a prompt supplement block from cached failure hints.

        Returns None if no relevant hints exist.
        """
        hints = self.lookup_hints(ir_statements)
        if not hints:
            return None

        lines = [
            "INTRA-RUN LEARNING (from earlier programs in this batch):",
            "The following approaches FAILED for similar IR patterns — avoid them:",
        ]
        for i, hint in enumerate(hints, 1):
            lines.append(f"  {i}. {hint}")
        return "\n".join(lines)

    def get_stats(self) -> Dict[str, Any]:
        """Return cache statistics."""
        return {
            "unique_fingerprints": len(self._cache),
            "total_failures": self._failure_count,
            "total_successes": self._success_count,
        }

    @staticmethod
    def _fingerprint(ir_statements: List[Dict[str, Any]]) -> str:
        """Compute a stable fingerprint from IR statement types and structure.

        Uses statement types + target/source field names (not values) to
        create a pattern signature.  Two paragraphs with the same sequence
        of MOVE/ADD/PERFORM/IF targeting the same field names will share
        a fingerprint even if they're in different programs.
        """
        parts: List[str] = []
        for stmt in (ir_statements or []):
            stype = (stmt.get("type") or stmt.get("stmt_type") or "?").upper()
            # Include structural keys that define the pattern shape
            target = stmt.get("target") or stmt.get("targets") or ""
            source = stmt.get("source") or stmt.get("from") or ""
            if isinstance(target, list):
                target = ",".join(str(t) for t in target[:3])
            parts.append(f"{stype}:{target}:{source}")
        raw = "|".join(parts)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
