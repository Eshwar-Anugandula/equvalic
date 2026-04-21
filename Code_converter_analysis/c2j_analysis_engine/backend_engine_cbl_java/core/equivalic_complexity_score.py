"""
Equivalic Complexity Score - Business Scoring Layer

Takes primitives + derived metrics and produces business-facing scores:
- Weighted Equivalic composite score
- T-shirt sizing (AUTOMATED / STANDARD / COMPLEX / CRITICAL_RISK)
- Conversion risk profile
- Effort estimation
- Actionable recommendations

This module NEVER touches AST or source code directly.
All raw data comes from PrimitiveResult (extracted once, consumed many times).

Architecture: Primitives → Derived Metrics → Business Scores
              (extraction)  (analyzer)        (THIS MODULE)
"""

import math
from typing import Dict, Any, List, Optional
from core.complexity_primitives import PrimitiveResult, ANTI_PATTERN_PENALTIES
from utils.system_logging import SystemLogger

logger = SystemLogger("core.equivalic_complexity_score")


# Tuneable weights (Phase 3 optimization via A/B testing)
WEIGHTS = {
    "cyclomatic": 0.25,
    "halstead": 0.20,
    "heuristic": 0.30,
    "anti_pattern_penalty": 0.25,
}

# Reference maxima for log-based normalization
NORMALIZATION_REFERENCE = {
    "cyclomatic": 50,
    "halstead": 5000,
    "heuristic": 200,
    "anti_pattern": 200,
}


class EquivicComplexityScore:
    """Business scoring layer. Takes primitives + derived metrics. No extraction."""

    def __init__(self):
        self.logger = logger

    def calculate_equivalic_score(
        self,
        primitives: PrimitiveResult,
        cyclomatic: float,
        halstead: float,
        heuristic: float,
        maintainability_index: float,
    ) -> Dict[str, Any]:
        """
        Calculate unified Equivalic Complexity Score.

        Args:
            primitives: Raw counts (for anti-pattern counts + LOC)
            cyclomatic: Raw CC from analyzer
            halstead: Raw Halstead Volume from analyzer
            heuristic: Raw heuristic score from analyzer
            maintainability_index: Canonical MI from analyzer
        """
        try:
            norm_cc = _normalize(cyclomatic, "cyclomatic")
            norm_hal = _normalize(halstead, "halstead")
            norm_heur = _normalize(heuristic, "heuristic")

            anti_pattern_penalty = _calculate_anti_pattern_penalty(
                primitives.anti_pattern_counts
            )
            norm_penalty = _normalize(anti_pattern_penalty, "anti_pattern")

            weighted_score = (
                norm_cc * WEIGHTS["cyclomatic"]
                + norm_hal * WEIGHTS["halstead"]
                + norm_heur * WEIGHTS["heuristic"]
                + norm_penalty * WEIGHTS["anti_pattern_penalty"]
            )
            composite = max(0.0, min(100.0, weighted_score))

            # CICS-DB2 hybrid penalty: programs with both CICS commands and
            # SQL statements are disproportionately harder to convert
            is_hybrid = (
                primitives.cics_command_count > 0
                and primitives.sql_statement_count > 0
            )
            hybrid_multiplier = 1.0
            if is_hybrid:
                hybrid_multiplier = 1.25
                composite = min(100.0, composite * hybrid_multiplier)

            tshirt = _map_to_tshirt_size(composite)
            risk = _assess_conversion_risk(composite, anti_pattern_penalty)

            return {
                "equivalic_score": round(composite, 1),
                "score_components": {
                    "cyclomatic_normalized": round(norm_cc, 1),
                    "halstead_normalized": round(norm_hal, 1),
                    "heuristic_normalized": round(norm_heur, 1),
                    "anti_pattern_penalty": round(norm_penalty, 1),
                    "maintainability_index": round(maintainability_index, 1),
                },
                "cics_db2_hybrid": is_hybrid,
                "hybrid_multiplier": hybrid_multiplier,
                "tshirt_size": tshirt,
                "business_category": _tshirt_to_business_category(tshirt),
                "conversion_risk": risk,
                "recommendations": _generate_recommendations(
                    composite, anti_pattern_penalty, tshirt
                ),
                "estimated_effort": _estimate_effort(composite, primitives.loc),
                "detected_anti_patterns": _get_detected_anti_patterns(
                    primitives.anti_pattern_counts
                ),
            }

        except Exception as e:
            self.logger.error(f"Error calculating Equivalic score: {e}")
            return _get_default_equivalic_score()


# ── Pure functions ──


def _normalize(value: float, metric_type: str) -> float:
    """Log-curve normalization to 0-100."""
    ref_max = NORMALIZATION_REFERENCE.get(metric_type, 100)
    if value <= 0:
        return 0.0
    normalized = 100.0 * math.log(1 + value) / math.log(1 + ref_max)
    return min(100.0, max(0.0, normalized))


def _calculate_anti_pattern_penalty(anti_pattern_counts: Dict[str, float]) -> float:
    """Sum(count × penalty) for each detected anti-pattern. Pure arithmetic."""
    total = 0.0
    for pattern, count in anti_pattern_counts.items():
        penalty = ANTI_PATTERN_PENALTIES.get(pattern, 0)
        total += penalty * count
    return total


def _map_to_tshirt_size(score: float) -> str:
    if score <= 30:
        return "AUTOMATED"
    elif score <= 50:
        return "STANDARD"
    elif score <= 85:
        return "COMPLEX"
    return "CRITICAL_RISK"


def _tshirt_to_business_category(tshirt: str) -> Dict[str, Any]:
    categories = {
        "AUTOMATED": {
            "automation_level": "100%",
            "human_review": "None",
            "estimated_success_rate": "95%+",
            "priority": "Low - Quick wins",
            "team_assignment": "Autonomous pipeline",
        },
        "STANDARD": {
            "automation_level": "High (80%)",
            "human_review": "QA gates only",
            "estimated_success_rate": "85%",
            "priority": "Normal - Volume migration",
            "team_assignment": "Standard conversion team",
        },
        "COMPLEX": {
            "automation_level": "Medium (50%)",
            "human_review": "Architecture checkpoint",
            "estimated_success_rate": "70%",
            "priority": "High - Requires planning",
            "team_assignment": "Senior engineers + LLM tuning",
        },
        "CRITICAL_RISK": {
            "automation_level": "Low (20%)",
            "human_review": "Full architect review before processing",
            "estimated_success_rate": "40%",
            "priority": "Critical - Manual rewrite may be faster",
            "team_assignment": "Specialist architects + manual coding",
        },
    }
    return categories.get(tshirt, {})


def _assess_conversion_risk(score: float, anti_pattern_penalty: float) -> Dict[str, Any]:
    if score <= 30:
        risk_level = "LOW"
    elif score <= 50:
        risk_level = "MEDIUM"
    elif score <= 85:
        risk_level = "HIGH"
    else:
        risk_level = "CRITICAL"

    token_multiplier = round(1.0 + (score / 100) * 4, 2)

    if anti_pattern_penalty > 100:
        ap_severity = "CRITICAL"
    elif anti_pattern_penalty > 50:
        ap_severity = "HIGH"
    elif anti_pattern_penalty > 20:
        ap_severity = "MEDIUM"
    else:
        ap_severity = "LOW"

    return {
        "risk_level": risk_level,
        "estimated_token_multiplier": token_multiplier,
        "compilation_failure_probability": round(min(score / 100, 1.0) * 0.5, 2),
        "syntax_error_probability": round(min(score / 100, 1.0) * 0.3, 2),
        "anti_pattern_severity": ap_severity,
        "recommendation": _risk_recommendation(score, anti_pattern_penalty),
    }


def _risk_recommendation(score: float, penalty: float) -> str:
    if score <= 30:
        return "✅ READY: Send to automated pipeline immediately"
    elif score <= 50:
        return "⚠️ STANDARD: Standard conversion process. Monitor QA gates."
    elif score <= 85:
        if penalty > 50:
            return "🔴 COMPLEX + ANTI-PATTERNS: Recommend prompt engineering + program splitting"
        return "🟡 COMPLEX: May require custom handling. Consider staged conversion."
    else:
        if penalty > 100:
            return "🛑 CRITICAL: Recommend manual rewrite. LLM conversion likely to fail."
        return "🛑 CRITICAL: Architect review required. High risk of compilation failure."


def _generate_recommendations(
    score: float, penalty: float, tshirt: str
) -> List[str]:
    recommendations = []
    if tshirt == "AUTOMATED":
        recommendations.append("👍 Queue for Wave 1 (automated batch)")
        recommendations.append("📊 No human intervention needed")
    elif tshirt == "STANDARD":
        recommendations.append("→ Queue for Wave 2 (standard pipeline)")
        recommendations.append("✓ Will likely pass compilation on first attempt")
    elif tshirt == "COMPLEX":
        recommendations.append("→ Queue for Wave 3 (senior engineers)")
        recommendations.append("🔧 Prepare custom prompts for LLM")
        recommendations.append("📌 Consider program decomposition before conversion")
    else:
        if penalty > 100:
            recommendations.append(
                "🛑 Recommend manual rewrite instead of AI conversion"
            )
            recommendations.append(
                "📋 Document manually - faster than debugging LLM output"
            )
        recommendations.append("→ Escalate to architecture review board")
        recommendations.append("⚠️ Plan for 3-5x normal token budget")
        recommendations.append("🔍 Intensive prompt engineering required")
        recommendations.append("⏱️ Allocate 2-3 weeks senior engineer time")
    return recommendations


def _estimate_effort(score: float, loc: int) -> Dict[str, Any]:
    base_days = (loc / 1000) * 1.0
    multiplier = 1.0 + (score / 100) * 4
    adjusted_days = base_days * multiplier
    person_weeks = adjusted_days / 5

    if score <= 30:
        track = "Entry-level"
    elif score <= 50:
        track = "Mid-level"
    elif score <= 85:
        track = "Senior engineer"
    else:
        track = "Architect"

    return {
        "base_person_weeks_estimate": round((loc / 1000) / 5, 1),
        "adjusted_person_weeks": round(person_weeks, 1),
        "complexity_multiplier": round(multiplier, 2),
        "career_track_recommendation": track,
    }


def _get_detected_anti_patterns(
    anti_pattern_counts: Dict[str, float],
) -> List[Dict[str, Any]]:
    explanations = {
        "alter_statement": "Runtime GOTO modification - completely breaks LLM context",
        "go_to_depending": "Computed GOTO - unpredictable control flow",
        "nested_redefines": "Deep redefinition chains - confuses type system",
        "missing_end_if": "Implicit scope - ambiguous in conversion",
        "missing_end_evaluate": "Missing END-EVALUATE - implicit scope",
        "dynamic_call": "Runtime program name - cannot resolve at parse time",
        "self_modifying_code": "Code modifies itself - anti-pattern in modern languages",
        "complex_perform_varying": "Multiple VARYING clauses - complex loop logic",
        "deep_nesting": "Deeply nested structures - high cognitive load",
        "unstructured_flow": "Heavy GO TO usage - unstructured control flow",
        "obsolete_syntax": "Legacy COBOL features - no Java equivalent",
        "inline_perform": "PERFORM INLINE - harder to extract",
        "missing_end_perform": "Missing END-PERFORM - implicit scope",
    }

    patterns_found = []
    for pattern, penalty in ANTI_PATTERN_PENALTIES.items():
        count = anti_pattern_counts.get(pattern, 0)
        if count:
            if penalty >= 25:
                risk = "CRITICAL"
            elif penalty >= 15:
                risk = "HIGH"
            else:
                risk = "MEDIUM"

            patterns_found.append(
                {
                    "pattern": pattern,
                    "detected_count": count,
                    "penalty_per_occurrence": penalty,
                    "total_penalty": count * penalty,
                    "explanation": explanations.get(pattern, "Unknown anti-pattern"),
                    "conversion_risk": risk,
                }
            )
    return patterns_found


def _get_default_equivalic_score() -> Dict[str, Any]:
    return {
        "equivalic_score": 50,
        "score_components": {
            "cyclomatic_normalized": 0,
            "halstead_normalized": 0,
            "heuristic_normalized": 0,
            "anti_pattern_penalty": 0,
            "maintainability_index": 0,
        },
        "tshirt_size": "STANDARD",
        "business_category": {},
        "conversion_risk": {"risk_level": "UNKNOWN"},
        "recommendations": ["Unable to calculate score - using defaults"],
        "estimated_effort": {},
        "detected_anti_patterns": [],
    }
