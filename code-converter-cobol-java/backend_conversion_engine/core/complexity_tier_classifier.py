"""
Complexity tier classifier for COBOL programs.

Computes the complexity tier (SIMPLE, STANDARD, COMPLEX) from IR metrics
using priority-ordered, mutually exclusive, exhaustive rules.

Called once per program at Phase 0 entry.

Requirements traced: 1.1, 1.2
"""

from core.deep_agent_models import ComplexityTier, TierResult


class ComplexityTierClassifier:
    """Classifies a COBOL program into a complexity tier from IR metrics.

    Priority-ordered evaluation:
      1. COMPLEX  — cyclomatic complexity > 15 OR paragraph count > 100
      2. SIMPLE   — cyclomatic complexity < 5 AND paragraph count < 20
      3. STANDARD — all remaining (catch-all)
    """

    def classify(self, ir_data: dict) -> TierResult:
        """Classify a program from its IR data.

        Extracts cyclomatic complexity and paragraph count from the IR,
        then delegates to the shared priority-ordered evaluation logic.
        """
        cc = self._compute_cyclomatic_complexity(ir_data)
        pc = self._count_paragraphs(ir_data)
        return self.classify_from_metrics(cc, pc)

    def classify_from_metrics(self, cc: int, pc: int) -> TierResult:
        """Classify from raw cyclomatic complexity and paragraph count.

        Thin wrapper that bypasses IR parsing — used in property and unit
        tests to avoid constructing synthetic ir_data dicts.  Applies the
        same priority-ordered evaluation as ``classify()``.
        """
        # Step 1 — COMPLEX (evaluated first)
        if cc > 15 or pc > 100:
            tier = ComplexityTier.COMPLEX
        # Step 2 — SIMPLE (evaluated only if not COMPLEX)
        elif cc < 5 and pc < 20:
            tier = ComplexityTier.SIMPLE
        # Step 3 — STANDARD (catch-all)
        else:
            tier = ComplexityTier.STANDARD

        return TierResult(tier=tier, cyclomatic_complexity=cc, paragraph_count=pc)

    def _compute_cyclomatic_complexity(self, ir_data: dict) -> int:
        """Sum cyclomatic complexity across all paragraphs in the IR.

        The IR has a 'procedure_division' key containing 'paragraphs',
        each paragraph has a 'complexity' field (int).
        """
        paragraphs = (
            ir_data
            .get('procedure_division', {})
            .get('paragraphs', [])
        )
        return sum(p.get('complexity', 0) for p in paragraphs)

    def _count_paragraphs(self, ir_data: dict) -> int:
        """Count procedure division paragraphs in the IR."""
        return len(
            ir_data
            .get('procedure_division', {})
            .get('paragraphs', [])
        )
