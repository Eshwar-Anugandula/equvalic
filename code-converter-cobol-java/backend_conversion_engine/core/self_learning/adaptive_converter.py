"""
Adaptive Converter — applies learned patterns to COBOL AST conversion.

Before calling the LLM, checks if a similar pattern exists. If match
score >= threshold, uses the learned pattern and skips LLM. Otherwise
falls back to rule-based or LLM conversion.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .pattern_library import PatternLibrary
from .pattern_extractor import PatternExtractor
from .pattern_matcher import PatternMatcher, MatchResult
from .reinforcement import PatternReinforcement

logger = logging.getLogger(__name__)


@dataclass
class AdaptationResult:
    """Result of an adaptive conversion attempt."""
    ir_structure: Optional[Dict[str, Any]] = None
    java_code: Optional[str] = None
    method: str = "fallback"  # "pattern", "rule_based", "llm", "fallback"
    pattern_id: Optional[str] = None
    confidence: float = 0.0
    match_result: Optional[MatchResult] = None
    success: bool = False


class AdaptiveConverter:
    """Applies learned patterns with adaptation, falls back to rule-based/LLM."""

    PATTERN_USE_THRESHOLD = 0.6

    def __init__(
        self,
        pattern_library: PatternLibrary,
        pattern_extractor: PatternExtractor,
        pattern_matcher: PatternMatcher,
        pattern_reinforcement: PatternReinforcement,
        rule_based_converter=None,
    ):
        self.library = pattern_library
        self.extractor = pattern_extractor
        self.matcher = pattern_matcher
        self.reinforcement = pattern_reinforcement
        self.rule_based_converter = rule_based_converter
        self._stats = {"pattern_hits": 0, "pattern_misses": 0, "fallbacks": 0}

    def convert(self, cobol_ast: Dict[str, Any], use_llm_fallback: bool = True) -> AdaptationResult:
        """Convert COBOL AST using learned patterns if available."""
        try:
            sig = self.extractor.extract_signature(cobol_ast)
            matches = self.matcher.find_matches(sig, top_k=1)
        except Exception as e:
            logger.debug(f"Pattern matching failed: {e}")
            matches = []

        if matches and matches[0].confidence >= self.PATTERN_USE_THRESHOLD:
            best = matches[0]
            self._stats["pattern_hits"] += 1
            logger.info(f"Using learned pattern {best.pattern.id} (similarity={best.similarity:.2f})")
            return AdaptationResult(
                ir_structure=best.pattern.ir_template,
                java_code=best.pattern.java_template,
                method="pattern",
                pattern_id=best.pattern.id,
                confidence=best.confidence,
                match_result=best,
                success=True,
            )

        self._stats["pattern_misses"] += 1

        # Fallback to rule-based converter
        if self.rule_based_converter:
            try:
                ir = self.rule_based_converter.convert(cobol_ast)
                return AdaptationResult(ir_structure=ir, method="rule_based", success=True)
            except Exception as e:
                logger.debug(f"Rule-based conversion failed: {e}")

        self._stats["fallbacks"] += 1
        return AdaptationResult(method="fallback", success=False)

    def report_conversion_result(self, result: AdaptationResult, validation_score: float,
                                  compilation_success: bool = False) -> None:
        """Report feedback for reinforcement learning."""
        if result.pattern_id:
            self.reinforcement.update_from_feedback(
                result.pattern_id, compilation_success, validation_score,
            )

    def get_statistics(self) -> Dict[str, Any]:
        return dict(self._stats)
