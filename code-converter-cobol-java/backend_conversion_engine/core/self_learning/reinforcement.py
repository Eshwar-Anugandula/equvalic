"""
Pattern Reinforcement — updates pattern confidence based on conversion outcomes.

Implements:
- Confidence updates from validation feedback
- Pattern lifecycle transitions (CANDIDATE -> VALIDATED -> ACTIVE -> DEPRECATED)
- Pruning of low-confidence patterns
- Decay of unused patterns
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List

from .pattern_library import PatternLibrary, PatternStatus

logger = logging.getLogger(__name__)


class PatternReinforcement:
    """Updates pattern confidence and manages lifecycle transitions."""

    # Quality gates for lifecycle transitions
    VALIDATION_THRESHOLD = 3    # min examples to move CANDIDATE -> VALIDATED
    VALIDATION_CONFIDENCE = 0.8
    ACTIVATION_THRESHOLD = 5    # min examples to move VALIDATED -> ACTIVE
    ACTIVATION_USES = 10
    DEPRECATION_CONFIDENCE = 0.3
    PRUNE_CONFIDENCE = 0.1
    DECAY_DAYS = 30             # days of inactivity before decay

    def __init__(self, library: PatternLibrary):
        self.library = library
        self._updates = 0

    def update_from_feedback(self, pattern_id: str, success: bool, validation_score: float = 0.0) -> None:
        """Update pattern confidence from conversion feedback."""
        pattern = self.library.get_pattern(pattern_id)
        if not pattern:
            return

        # Record usage
        self.library.record_usage(pattern_id, success, validation_score)

        # Update confidence using exponential moving average
        alpha = 0.3
        outcome = validation_score if validation_score > 0 else (1.0 if success else 0.0)
        new_confidence = (1 - alpha) * pattern.confidence + alpha * outcome
        new_confidence = max(0.0, min(1.0, new_confidence))
        self.library.update_confidence(pattern_id, new_confidence)

        # Check lifecycle transitions
        self._check_lifecycle_transition(pattern_id)
        self._updates += 1

    def _check_lifecycle_transition(self, pattern_id: str) -> None:
        pattern = self.library.get_pattern(pattern_id)
        if not pattern:
            return

        conn = self.library._get_connection()

        if pattern.status == PatternStatus.CANDIDATE:
            if (pattern.learned_from >= self.VALIDATION_THRESHOLD
                    and pattern.confidence >= self.VALIDATION_CONFIDENCE):
                conn.execute("UPDATE patterns SET status=? WHERE id=?",
                             (PatternStatus.VALIDATED.value, pattern_id))
                conn.commit()
                logger.info(f"Pattern {pattern_id} promoted to VALIDATED")

        elif pattern.status == PatternStatus.VALIDATED:
            if (pattern.usage_count >= self.ACTIVATION_USES
                    and pattern.learned_from >= self.ACTIVATION_THRESHOLD):
                conn.execute("UPDATE patterns SET status=? WHERE id=?",
                             (PatternStatus.ACTIVE.value, pattern_id))
                conn.commit()
                logger.info(f"Pattern {pattern_id} promoted to ACTIVE")

        if pattern.confidence < self.DEPRECATION_CONFIDENCE and pattern.status in (
            PatternStatus.VALIDATED, PatternStatus.ACTIVE
        ):
            conn.execute("UPDATE patterns SET status=? WHERE id=?",
                         (PatternStatus.DEPRECATED.value, pattern_id))
            conn.commit()
            logger.info(f"Pattern {pattern_id} deprecated (low confidence)")

    def prune_low_confidence_patterns(self) -> int:
        """Remove patterns with very low confidence."""
        conn = self.library._get_connection()
        result = conn.execute(
            "DELETE FROM patterns WHERE confidence < ? AND status IN ('candidate','deprecated')",
            (self.PRUNE_CONFIDENCE,),
        )
        conn.commit()
        pruned = result.rowcount
        if pruned:
            logger.info(f"Pruned {pruned} low-confidence patterns")
        return pruned

    def decay_unused_patterns(self) -> int:
        """Reduce confidence of patterns not used recently."""
        cutoff = (datetime.now() - timedelta(days=self.DECAY_DAYS)).isoformat()
        conn = self.library._get_connection()
        rows = conn.execute(
            "SELECT id, confidence FROM patterns WHERE (last_used IS NULL OR last_used < ?) AND status != 'archived'",
            (cutoff,),
        ).fetchall()
        decayed = 0
        for row in rows:
            new_conf = max(0.0, row["confidence"] * 0.9)
            conn.execute("UPDATE patterns SET confidence=? WHERE id=?", (new_conf, row["id"]))
            decayed += 1
        conn.commit()
        return decayed

    def get_statistics(self) -> Dict[str, Any]:
        return {"total_updates": self._updates}
