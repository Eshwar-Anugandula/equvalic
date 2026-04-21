"""
Pattern Matcher — finds similar patterns for unknown COBOL inputs using cosine similarity.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from .pattern_library import PatternLibrary, PatternSignature, LearnedPattern

logger = logging.getLogger(__name__)


@dataclass
class MatchResult:
    """Result of a pattern match attempt."""
    pattern: Optional[LearnedPattern] = None
    similarity: float = 0.0
    method: str = "none"  # "exact", "similar", "none"
    confidence: float = 0.0


class PatternMatcher:
    """Finds similar patterns using cosine similarity on signature vectors."""

    SIMILARITY_THRESHOLD = 0.6  # Minimum cosine similarity to consider a match
    EXACT_THRESHOLD = 0.95

    def __init__(self, library: PatternLibrary, extractor=None):
        self.library = library
        self.extractor = extractor
        self._cache: Dict[str, List[Tuple[LearnedPattern, List[float]]]] = {}

    def find_matches(self, signature: PatternSignature, top_k: int = 5) -> List[MatchResult]:
        """Find top-k matching patterns for a given signature."""
        query_vec = signature.to_vector()
        active_patterns = self.library.get_active_patterns()
        if not active_patterns:
            return []

        scored: List[Tuple[float, LearnedPattern]] = []
        for pattern in active_patterns:
            pat_vec = pattern.signature.to_vector()
            sim = self._cosine_similarity(query_vec, pat_vec)
            if sim >= self.SIMILARITY_THRESHOLD:
                scored.append((sim, pattern))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for sim, pattern in scored[:top_k]:
            method = "exact" if sim >= self.EXACT_THRESHOLD else "similar"
            combined_conf = sim * pattern.confidence
            results.append(MatchResult(
                pattern=pattern, similarity=sim,
                method=method, confidence=combined_conf,
            ))
        return results

    def classify_pattern(self, cobol_ast: Dict[str, Any]) -> Tuple[str, float]:
        """Classify a COBOL pattern as known, similar, or unknown."""
        if self.extractor is None:
            return ("unknown", 0.0)
        try:
            sig = self.extractor.extract_signature(cobol_ast)
        except Exception:
            return ("unknown", 0.0)
        matches = self.find_matches(sig, top_k=1)
        if not matches:
            return ("unknown", 0.0)
        best = matches[0]
        if best.method == "exact":
            return ("known", best.confidence)
        return ("similar", best.confidence)

    def invalidate_cache(self):
        self._cache.clear()

    @staticmethod
    def _cosine_similarity(a: List[float], b: List[float]) -> float:
        if len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        mag_a = math.sqrt(sum(x * x for x in a))
        mag_b = math.sqrt(sum(x * x for x in b))
        if mag_a == 0 or mag_b == 0:
            return 0.0
        return dot / (mag_a * mag_b)
