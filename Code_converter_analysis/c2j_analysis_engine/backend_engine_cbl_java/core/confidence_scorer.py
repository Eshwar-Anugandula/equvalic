"""
Confidence Scorer
Calculates sanitization confidence scores to track LLM quality over time.
Implements the Enhancement from the strategy.
"""

from typing import Dict, List, Any
from dataclasses import dataclass, field
from enum import Enum

from core.sanitization_config import SANITIZATION_SCORE_WEIGHTS


class ConfidenceLevel(Enum):
    """Confidence level classification"""
    PERFECT = "PERFECT"      # score == 0
    EXCELLENT = "EXCELLENT"  # score <= 2
    GOOD = "GOOD"            # score <= 5
    FAIR = "FAIR"            # score <= 10
    POOR = "POOR"            # score > 10


@dataclass
class Fix:
    """Represents a single fix applied"""
    fix_type: str
    weight: int
    description: str
    old_value: str = ""
    new_value: str = ""


@dataclass
class ConfidenceScore:
    """Confidence score for a single file"""
    file_path: str
    score: int
    level: ConfidenceLevel
    fixes: List[Fix] = field(default_factory=list)
    recommendation: str = ""
    
    def add_fix(self, fix: Fix):
        """Add a fix and update score"""
        self.fixes.append(fix)
        self.score += fix.weight
        self._update_level()
        self._update_recommendation()
    
    def _update_level(self):
        """Update confidence level based on score"""
        if self.score == 0:
            self.level = ConfidenceLevel.PERFECT
        elif self.score <= 2:
            self.level = ConfidenceLevel.EXCELLENT
        elif self.score <= 5:
            self.level = ConfidenceLevel.GOOD
        elif self.score <= 10:
            self.level = ConfidenceLevel.FAIR
        else:
            self.level = ConfidenceLevel.POOR
    
    def _update_recommendation(self):
        """Update recommendation based on level"""
        if self.level == ConfidenceLevel.PERFECT:
            self.recommendation = "No fixes needed - excellent LLM output"
        elif self.level == ConfidenceLevel.EXCELLENT:
            self.recommendation = "Minor fixes only - good LLM quality"
        elif self.level == ConfidenceLevel.GOOD:
            self.recommendation = "Moderate fixes - acceptable LLM quality"
        elif self.level == ConfidenceLevel.FAIR:
            self.recommendation = "Significant fixes - monitor LLM prompt quality"
        else:
            self.recommendation = "Major fixes required - investigate LLM prompts and blueprint"
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging"""
        return {
            "file_path": self.file_path,
            "score": self.score,
            "level": self.level.value,
            "fixes_count": len(self.fixes),
            "fixes": [
                {
                    "type": fix.fix_type,
                    "weight": fix.weight,
                    "description": fix.description,
                    "old_value": fix.old_value,
                    "new_value": fix.new_value
                }
                for fix in self.fixes
            ],
            "recommendation": self.recommendation
        }


@dataclass
class AggregatedScore:
    """Aggregated confidence scores for a conversion"""
    conversion_id: str
    files_processed: int = 0
    files_fixed: int = 0
    total_score: int = 0
    file_scores: List[ConfidenceScore] = field(default_factory=list)
    
    @property
    def average_score(self) -> float:
        """Calculate average score"""
        return self.total_score / self.files_processed if self.files_processed > 0 else 0.0
    
    @property
    def fix_rate(self) -> float:
        """Calculate percentage of files that needed fixes"""
        return (self.files_fixed / self.files_processed * 100) if self.files_processed > 0 else 0.0
    
    def add_file_score(self, score: ConfidenceScore):
        """Add a file score to aggregation"""
        self.file_scores.append(score)
        self.files_processed += 1
        self.total_score += score.score
        if score.score > 0:
            self.files_fixed += 1
    
    def get_distribution(self) -> Dict[str, int]:
        """Get distribution of confidence levels"""
        distribution = {level.value: 0 for level in ConfidenceLevel}
        for score in self.file_scores:
            distribution[score.level.value] += 1
        return distribution
    
    def get_overall_level(self) -> ConfidenceLevel:
        """Get overall confidence level based on average"""
        avg = self.average_score
        if avg == 0:
            return ConfidenceLevel.PERFECT
        elif avg <= 2:
            return ConfidenceLevel.EXCELLENT
        elif avg <= 5:
            return ConfidenceLevel.GOOD
        elif avg <= 10:
            return ConfidenceLevel.FAIR
        else:
            return ConfidenceLevel.POOR
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging"""
        distribution = self.get_distribution()
        return {
            "conversion_id": self.conversion_id,
            "files_processed": self.files_processed,
            "files_fixed": self.files_fixed,
            "fix_rate": f"{self.fix_rate:.1f}%",
            "total_score": self.total_score,
            "average_score": f"{self.average_score:.1f}",
            "overall_level": self.get_overall_level().value,
            "distribution": distribution,
            "file_scores": [score.to_dict() for score in self.file_scores]
        }


class ConfidenceScorer:
    """Calculates and tracks confidence scores"""
    
    def __init__(self):
        self.weights = SANITIZATION_SCORE_WEIGHTS
    
    def create_file_score(self, file_path: str) -> ConfidenceScore:
        """Create a new confidence score for a file"""
        return ConfidenceScore(
            file_path=file_path,
            score=0,
            level=ConfidenceLevel.PERFECT,
            fixes=[],
            recommendation=""
        )
    
    def create_aggregated_score(self, conversion_id: str) -> AggregatedScore:
        """Create a new aggregated score for a conversion"""
        return AggregatedScore(conversion_id=conversion_id)
    
    def record_fix(
        self, 
        score: ConfidenceScore, 
        fix_type: str, 
        description: str,
        old_value: str = "",
        new_value: str = ""
    ):
        """Record a fix and update score"""
        weight = self.weights.get(fix_type, 1)
        fix = Fix(
            fix_type=fix_type,
            weight=weight,
            description=description,
            old_value=old_value,
            new_value=new_value
        )
        score.add_fix(fix)
