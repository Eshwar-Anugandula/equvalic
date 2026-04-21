"""
Complexity Analyzer - Derived Metrics Layer

Derives all complexity metrics from primitives. Never touches AST or source directly.

Architecture: Primitives → Derived Metrics → Business Scores
              (extraction)  (THIS MODULE)     (equivalic)

Metrics computed:
1. Cyclomatic Complexity - standard McCabe (1 + decision_points)
2. Halstead Volume - standard formula V = N * log2(n)
3. Heuristic Complexity - weighted COBOL statement types
4. Maintainability Index - canonical SEI formula
5. Equivalic Score - unified business metric (delegated)
"""

import math
from typing import Dict, Any, Tuple, Optional
from core.complexity_primitives import ComplexityPrimitives, PrimitiveResult
from core.equivalic_complexity_score import EquivicComplexityScore
from utils.system_logging import SystemLogger

logger = SystemLogger("core.complexity_analyzer")


# Reference maxima for log-based normalization
# score = 100 * log(1 + raw) / log(1 + ref_max)
NORMALIZATION_REFERENCE = {
    "cyclomatic": 50,
    "halstead": 5000,
    "heuristic": 200,
}


class ComplexityAnalyzer:
    """Derives all complexity metrics from primitives. Pure math, no extraction."""

    def __init__(self):
        self.logger = logger
        self.equivalic_scorer = EquivicComplexityScore()

    def calculate_all_metrics(
        self, ast_data: Dict[str, Any], source_code: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Public entry point (backward-compatible with ir_enricher.py).
        Extracts primitives → derives metrics → calls equivalic → returns combined.
        """
        try:
            primitives = ComplexityPrimitives.extract(ast_data, source_code)

            cc = self.calculate_cyclomatic(primitives)
            halstead = self.calculate_halstead_volume(primitives)
            heuristic = self.calculate_heuristic(primitives)
            mi = self.calculate_maintainability_index(cc, halstead, primitives.loc)

            norm_cc, cc_capped = _log_normalize(cc, "cyclomatic")
            norm_hal, hal_capped = _log_normalize(halstead, "halstead")
            norm_heur, heur_capped = _log_normalize(heuristic, "heuristic")
            composite = (norm_cc + norm_hal + norm_heur) / 3

            equivalic = self.equivalic_scorer.calculate_equivalic_score(
                primitives=primitives,
                cyclomatic=cc,
                halstead=halstead,
                heuristic=heuristic,
                maintainability_index=mi,
            )

            return {
                "cyclomatic": {
                    "raw_value": cc,
                    "normalized_score": round(norm_cc, 1),
                    "capped": cc_capped,
                    "complexity_level": _classify_cyclomatic(cc),
                    "description": _describe_cyclomatic(cc),
                },
                "halstead": {
                    "raw_value": round(halstead, 1),
                    "normalized_score": round(norm_hal, 1),
                    "capped": hal_capped,
                    "complexity_level": _classify_halstead(halstead),
                    "description": _describe_halstead(halstead),
                },
                "heuristic": {
                    "raw_value": round(heuristic, 1),
                    "normalized_score": round(norm_heur, 1),
                    "capped": heur_capped,
                    "complexity_level": _classify_heuristic(heuristic),
                    "description": _describe_heuristic(heuristic),
                },
                "composite_score": round(composite, 1),
                "overall_level": _classify_composite(composite),
                "maintainability": _build_maintainability_result(mi),
                "equivalic": equivalic,
            }
        except Exception as e:
            self.logger.error(f"Error calculating complexity metrics: {e}")
            return _get_default_metrics()

    # ── Derived metric calculations (pure math on primitives) ──

    @staticmethod
    def calculate_cyclomatic(p: PrimitiveResult) -> float:
        """
        CC = 1 + decision_points + nesting_bonus(if depth > 4)
        Standard McCabe: ELSE is NOT a decision point.
        """
        cc = 1.0 + p.decision_point_count
        if p.max_nesting_depth > 4:
            cc += (p.max_nesting_depth - 4) * 0.5
        return max(1.0, cc)

    @staticmethod
    def calculate_halstead_volume(p: PrimitiveResult) -> float:
        """
        Standard Halstead Volume: V = N * log2(n)
        N = N1 + N2 (total operators + total operands)
        n = n1 + n2 (distinct operators + distinct operands)
        """
        vocabulary = p.n1 + p.n2
        length = p.N1 + p.N2
        if vocabulary <= 1:
            return 1.0
        return max(1.0, length * math.log2(vocabulary))

    @staticmethod
    def calculate_heuristic(p: PrimitiveResult) -> float:
        """
        Heuristic = nesting_weighted_score + sql/cics/file bonuses.
        The nesting-weighted score was pre-computed during primitive extraction.
        """
        score = p.nesting_weighted_heuristic_score
        score += p.sql_statement_count * 0.3
        score += p.cics_command_count * 0.5
        score += p.file_operation_count * 0.2
        return max(1.0, score)

    @staticmethod
    def calculate_maintainability_index(cc: float, halstead_volume: float, loc: int) -> float:
        """
        Canonical SEI Maintainability Index.
        MI = 171 - 5.2*ln(V) - 0.23*G - 16.2*ln(LOC)
        Single source of truth across the codebase.
        """
        v = max(1.0, halstead_volume)
        g = cc
        l = max(1, loc)
        mi = 171 - (5.2 * math.log(v)) - (0.23 * g) - (16.2 * math.log(l))
        return max(0.0, min(100.0, mi))


# ── Pure functions (no state, no self) ──

def _log_normalize(raw: float, metric_type: str) -> Tuple[float, bool]:
    """100 * log(1+raw) / log(1+ref_max). Returns (score, is_capped)."""
    ref_max = NORMALIZATION_REFERENCE.get(metric_type, 100)
    if raw <= 0:
        return 0.0, False
    normalized = 100.0 * math.log(1 + raw) / math.log(1 + ref_max)
    capped = normalized > 100.0
    return min(100.0, max(0.0, normalized)), capped


def _classify_cyclomatic(cc: float) -> str:
    if cc <= 1:
        return "TRIVIAL"
    elif cc <= 5:
        return "SIMPLE"
    elif cc <= 10:
        return "MODERATE"
    elif cc <= 20:
        return "COMPLEX"
    return "HIGHLY_COMPLEX"


def _classify_halstead(h: float) -> str:
    if h <= 100:
        return "TRIVIAL"
    elif h <= 500:
        return "SIMPLE"
    elif h <= 2000:
        return "MODERATE"
    elif h <= 5000:
        return "COMPLEX"
    return "HIGHLY_COMPLEX"


def _classify_heuristic(hc: float) -> str:
    if hc <= 10:
        return "LOW"
    elif hc <= 25:
        return "MEDIUM"
    elif hc <= 50:
        return "HIGH"
    return "VERY_HIGH"


def _classify_composite(composite: float) -> str:
    if composite <= 20:
        return "LOW"
    elif composite <= 40:
        return "MEDIUM"
    elif composite <= 60:
        return "HIGH"
    return "VERY_HIGH"


def _describe_cyclomatic(cc: float) -> str:
    return {
        "TRIVIAL": "Straight-line code, no branching",
        "SIMPLE": "Few decision points, easy to test",
        "MODERATE": "Multiple paths, moderate testing effort",
        "COMPLEX": "Many paths, difficult to test thoroughly",
        "HIGHLY_COMPLEX": "Very many paths, requires comprehensive testing",
    }.get(_classify_cyclomatic(cc), "Unknown")


def _describe_halstead(h: float) -> str:
    return {
        "TRIVIAL": "Minimal operators/operands",
        "SIMPLE": "Straightforward implementation",
        "MODERATE": "Standard complexity for size",
        "COMPLEX": "Higher diversity of operations",
        "HIGHLY_COMPLEX": "Very diverse operator/operand usage",
    }.get(_classify_halstead(h), "Unknown")


def _describe_heuristic(hc: float) -> str:
    return {
        "LOW": "Simple control flow, easy to understand",
        "MEDIUM": "Moderate complexity, readable with effort",
        "HIGH": "Complex logic, requires careful analysis",
        "VERY_HIGH": "Highly complex, difficult to maintain",
    }.get(_classify_heuristic(hc), "Unknown")


def _build_maintainability_result(mi: float) -> Dict[str, Any]:
    if mi >= 85:
        level = "HIGHLY_MAINTAINABLE"
    elif mi >= 70:
        level = "MAINTAINABLE"
    elif mi >= 55:
        level = "MODERATELY_MAINTAINABLE"
    else:
        level = "DIFFICULT_TO_MAINTAIN"

    recommendations = {
        "HIGHLY_MAINTAINABLE": "Code is easy to maintain. No immediate refactoring needed.",
        "MAINTAINABLE": "Code is maintainable. Consider minor improvements.",
        "MODERATELY_MAINTAINABLE": "Code needs refactoring for better maintainability.",
        "DIFFICULT_TO_MAINTAIN": "Code requires significant refactoring. Priority: High.",
    }
    return {
        "maintainability_index": round(mi, 1),
        "level": level,
        "recommendation": recommendations.get(level, "Review complexity metrics."),
    }


def _get_default_metrics() -> Dict[str, Any]:
    return {
        "cyclomatic": {"raw_value": 1, "normalized_score": 0, "capped": False, "complexity_level": "UNKNOWN", "description": "Unable to calculate"},
        "halstead": {"raw_value": 1, "normalized_score": 0, "capped": False, "complexity_level": "UNKNOWN", "description": "Unable to calculate"},
        "heuristic": {"raw_value": 1, "normalized_score": 0, "capped": False, "complexity_level": "UNKNOWN", "description": "Unable to calculate"},
        "composite_score": 0,
        "overall_level": "UNKNOWN",
        "maintainability": {"maintainability_index": 0, "level": "UNKNOWN", "recommendation": "Unable to calculate"},
        "equivalic": {
            "equivalic_score": 50,
            "tshirt_size": "UNKNOWN",
            "conversion_risk": {"risk_level": "UNKNOWN"},
            "recommendations": ["Unable to calculate metrics"],
        },
    }
