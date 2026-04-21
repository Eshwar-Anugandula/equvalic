"""
Confidence Scorer - Paragraph Complexity Analysis

This module scores paragraph complexity and assigns confidence levels
to guide validation effort and flag paragraphs for human review.

Complexity indicators:
- Simple MOVE/IF statements -> High confidence
- COMPUTE with formulas -> Medium confidence
- SQL operations -> Low confidence
- File I/O -> Low confidence
- Nested PERFORM loops -> Low confidence

Architecture Improvement #9 from IMPROVEMENT_RECOMMENDATIONS.md
"""

import logging
from dataclasses import dataclass
from typing import Dict, List, Any, Optional
from enum import Enum

logger = logging.getLogger(__name__)


class ConfidenceLevel(Enum):
    """Confidence level classifications"""
    HIGH = "HIGH"           # 90%+ - Auto-approve
    MEDIUM = "MEDIUM"       # 60-89% - Standard review
    LOW = "LOW"             # 40-59% - Enhanced review
    VERY_LOW = "VERY_LOW"   # <40% - Human review required


@dataclass
class ComplexityIndicator:
    """Individual complexity indicator"""
    name: str
    weight: float  # 0.0 to 1.0 (higher = more complex)
    count: int
    description: str


@dataclass
class ConfidenceScore:
    """Complete confidence scoring result"""
    paragraph_name: str
    raw_score: float          # 0.0 to 1.0
    confidence_level: ConfidenceLevel
    confidence_percentage: int
    indicators: List[ComplexityIndicator]
    recommendation: str
    requires_human_review: bool
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'paragraph_name': self.paragraph_name,
            'confidence_percentage': self.confidence_percentage,
            'confidence_level': self.confidence_level.value,
            'requires_human_review': self.requires_human_review,
            'recommendation': self.recommendation,
            'indicators': [
                {
                    'name': i.name,
                    'count': i.count,
                    'weight': i.weight,
                    'description': i.description
                }
                for i in self.indicators
            ]
        }


class ConfidenceScorer:
    """
    Scores paragraph complexity to determine confidence level
    
    High-confidence paragraphs get quick validation.
    Low-confidence paragraphs get enhanced review or human flagging.
    """
    
    # Complexity weights for different statement types
    # Higher weight = more complex = lower confidence
    COMPLEXITY_WEIGHTS = {
        # Simple operations (low complexity)
        'MOVE': 0.05,
        'SET': 0.05,
        'INITIALIZE': 0.05,
        'CONTINUE': 0.0,
        'DISPLAY': 0.05,
        
        # Moderate operations
        'IF': 0.10,
        'EVALUATE': 0.15,
        'ADD': 0.10,
        'SUBTRACT': 0.10,
        'MULTIPLY': 0.10,
        'DIVIDE': 0.12,
        'COMPUTE': 0.20,
        
        # Control flow
        'PERFORM': 0.15,
        'PERFORM_UNTIL': 0.25,
        'PERFORM_VARYING': 0.30,
        'GO': 0.10,
        'GOTO': 0.10,
        
        # String operations
        'STRING': 0.20,
        'UNSTRING': 0.25,
        'INSPECT': 0.20,
        
        # File I/O (high complexity)
        'OPEN': 0.25,
        'CLOSE': 0.15,
        'READ': 0.30,
        'WRITE': 0.30,
        'REWRITE': 0.30,
        'DELETE': 0.30,
        
        # SQL (highest complexity)
        'EXEC_SQL': 0.40,
        'SQL': 0.40,
        
        # Other
        'CALL': 0.25,
        'ACCEPT': 0.15,
        'STOP': 0.10,
    }
    
    # Thresholds for confidence levels
    CONFIDENCE_THRESHOLDS = {
        ConfidenceLevel.HIGH: 0.90,
        ConfidenceLevel.MEDIUM: 0.60,
        ConfidenceLevel.LOW: 0.40,
        ConfidenceLevel.VERY_LOW: 0.0,
    }
    
    def __init__(self):
        """Initialize the scorer"""
        pass
    
    def score_paragraph(self, paragraph: Dict[str, Any]) -> ConfidenceScore:
        """
        Score a paragraph's complexity and determine confidence level
        
        Args:
            paragraph: Paragraph definition from IR
            
        Returns:
            ConfidenceScore with analysis
        """
        paragraph_name = paragraph.get('name', 'UNKNOWN')
        statements = paragraph.get('statements', [])
        
        # Collect complexity indicators
        indicators = self._analyze_statements(statements)
        
        # Calculate raw score (1.0 = high confidence, 0.0 = low confidence)
        total_weight = sum(i.weight * i.count for i in indicators)
        
        # Cap the total weight and invert to get confidence
        capped_weight = min(total_weight, 1.0)
        raw_score = 1.0 - capped_weight
        
        # Additional penalties
        raw_score = self._apply_structural_penalties(paragraph, raw_score)
        
        # Determine confidence level
        confidence_level = self._get_confidence_level(raw_score)
        
        # Generate recommendation
        recommendation = self._generate_recommendation(confidence_level, indicators)
        
        # Determine if human review is required
        requires_human_review = confidence_level in (
            ConfidenceLevel.LOW,
            ConfidenceLevel.VERY_LOW
        )
        
        return ConfidenceScore(
            paragraph_name=paragraph_name,
            raw_score=raw_score,
            confidence_level=confidence_level,
            confidence_percentage=int(raw_score * 100),
            indicators=indicators,
            recommendation=recommendation,
            requires_human_review=requires_human_review
        )
    
    def _analyze_statements(
        self,
        statements: List[Dict[str, Any]]
    ) -> List[ComplexityIndicator]:
        """Analyze statements and create complexity indicators"""
        indicators = []
        statement_counts = {}
        
        for stmt in statements:
            stmt_type = stmt.get('type', 'UNKNOWN').upper()
            statement_counts[stmt_type] = statement_counts.get(stmt_type, 0) + 1
        
        for stmt_type, count in statement_counts.items():
            weight = self.COMPLEXITY_WEIGHTS.get(stmt_type, 0.15)
            description = self._get_statement_description(stmt_type, count)
            
            indicators.append(ComplexityIndicator(
                name=stmt_type,
                weight=weight,
                count=count,
                description=description
            ))
        
        # Sort by weight (most complex first)
        indicators.sort(key=lambda x: x.weight * x.count, reverse=True)
        
        return indicators
    
    def _get_statement_description(self, stmt_type: str, count: int) -> str:
        """Get human-readable description for statement type"""
        descriptions = {
            'MOVE': f"{count} data movement(s)",
            'IF': f"{count} conditional(s)",
            'EVALUATE': f"{count} switch/case block(s)",
            'PERFORM': f"{count} procedure call(s)",
            'COMPUTE': f"{count} arithmetic computation(s)",
            'READ': f"{count} file/record read(s)",
            'WRITE': f"{count} file/record write(s)",
            'EXEC_SQL': f"{count} SQL statement(s)",
            'SQL': f"{count} SQL statement(s)",
            'OPEN': f"{count} file open(s)",
            'CLOSE': f"{count} file close(s)",
            'CALL': f"{count} subprogram call(s)",
            'STRING': f"{count} string concatenation(s)",
            'DISPLAY': f"{count} output statement(s)",
        }
        return descriptions.get(stmt_type, f"{count} {stmt_type} statement(s)")
    
    def _apply_structural_penalties(
        self,
        paragraph: Dict[str, Any],
        score: float
    ) -> float:
        """Apply additional penalties based on paragraph structure"""
        adjusted = score
        
        # Penalty for deeply nested code
        max_depth = paragraph.get('max_nesting_depth', 0)
        if max_depth > 3:
            adjusted -= 0.05 * (max_depth - 3)
        
        # Penalty for very long paragraphs
        statement_count = len(paragraph.get('statements', []))
        if statement_count > 20:
            adjusted -= 0.02 * (statement_count - 20) / 10
        
        # Penalty for multiple PERFORM UNTIL loops
        perform_untils = sum(
            1 for s in paragraph.get('statements', [])
            if s.get('type', '').upper() == 'PERFORM' and s.get('until')
        )
        if perform_untils > 1:
            adjusted -= 0.10 * perform_untils
        
        return max(0.0, min(1.0, adjusted))
    
    def _get_confidence_level(self, score: float) -> ConfidenceLevel:
        """Map score to confidence level"""
        if score >= self.CONFIDENCE_THRESHOLDS[ConfidenceLevel.HIGH]:
            return ConfidenceLevel.HIGH
        elif score >= self.CONFIDENCE_THRESHOLDS[ConfidenceLevel.MEDIUM]:
            return ConfidenceLevel.MEDIUM
        elif score >= self.CONFIDENCE_THRESHOLDS[ConfidenceLevel.LOW]:
            return ConfidenceLevel.LOW
        else:
            return ConfidenceLevel.VERY_LOW
    
    def _generate_recommendation(
        self,
        level: ConfidenceLevel,
        indicators: List[ComplexityIndicator]
    ) -> str:
        """Generate recommendation based on confidence level"""
        if level == ConfidenceLevel.HIGH:
            return "Auto-approve: Simple paragraph, standard validation sufficient"
        
        elif level == ConfidenceLevel.MEDIUM:
            return "Standard review: Moderate complexity, verify business logic"
        
        elif level == ConfidenceLevel.LOW:
            # Find the main complexity driver
            if indicators:
                main_driver = indicators[0]
                return (f"Enhanced review required: {main_driver.description} "
                       f"detected. Verify conversion correctness.")
            return "Enhanced review required: Complex paragraph"
        
        else:  # VERY_LOW
            return ("HUMAN REVIEW REQUIRED: High complexity paragraph. "
                   "Manual verification of business logic recommended.")
    
    def score_program(
        self,
        paragraphs: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Score all paragraphs in a program
        
        Args:
            paragraphs: List of paragraph definitions
            
        Returns:
            Summary with all scores
        """
        scores = []
        for para in paragraphs:
            score = self.score_paragraph(para)
            scores.append(score)
        
        # Aggregate statistics
        total = len(scores)
        high_count = sum(1 for s in scores if s.confidence_level == ConfidenceLevel.HIGH)
        medium_count = sum(1 for s in scores if s.confidence_level == ConfidenceLevel.MEDIUM)
        low_count = sum(1 for s in scores if s.confidence_level == ConfidenceLevel.LOW)
        very_low_count = sum(1 for s in scores if s.confidence_level == ConfidenceLevel.VERY_LOW)
        
        avg_confidence = sum(s.raw_score for s in scores) / total if total > 0 else 0
        
        requiring_review = [s for s in scores if s.requires_human_review]
        
        return {
            'total_paragraphs': total,
            'average_confidence': int(avg_confidence * 100),
            'distribution': {
                'HIGH': high_count,
                'MEDIUM': medium_count,
                'LOW': low_count,
                'VERY_LOW': very_low_count
            },
            'paragraphs_requiring_review': [
                {
                    'name': s.paragraph_name,
                    'confidence': s.confidence_percentage,
                    'recommendation': s.recommendation
                }
                for s in requiring_review
            ],
            'all_scores': [s.to_dict() for s in scores]
        }
    
    def generate_confidence_report(
        self,
        program_name: str,
        scores: List[ConfidenceScore]
    ) -> str:
        """
        Generate markdown report of confidence scores
        
        Args:
            program_name: Name of the program
            scores: List of ConfidenceScores
            
        Returns:
            Markdown formatted report
        """
        lines = [
            f"# Confidence Report: {program_name}",
            "",
            "## Summary",
            "",
        ]
        
        # Summary table
        total = len(scores)
        by_level = {}
        for level in ConfidenceLevel:
            by_level[level] = sum(1 for s in scores if s.confidence_level == level)
        
        avg = sum(s.raw_score for s in scores) / total if total > 0 else 0
        
        lines.extend([
            f"- **Total Paragraphs:** {total}",
            f"- **Average Confidence:** {int(avg * 100)}%",
            "",
            "### Distribution",
            "",
            "| Level | Count | Percentage |",
            "|-------|-------|------------|",
        ])
        
        for level in ConfidenceLevel:
            count = by_level[level]
            pct = (count / total * 100) if total > 0 else 0
            lines.append(f"| {level.value} | {count} | {pct:.1f}% |")
        
        # Detailed scores
        lines.extend([
            "",
            "## Paragraph Details",
            "",
            "| Paragraph | Confidence | Level | Recommendation |",
            "|-----------|------------|-------|----------------|",
        ])
        
        for score in sorted(scores, key=lambda s: s.raw_score):
            lines.append(
                f"| {score.paragraph_name} | {score.confidence_percentage}% | "
                f"{score.confidence_level.value} | {score.recommendation[:50]}... |"
            )
        
        # Paragraphs requiring review
        requiring_review = [s for s in scores if s.requires_human_review]
        if requiring_review:
            lines.extend([
                "",
                "## Paragraphs Requiring Human Review",
                "",
            ])
            for score in requiring_review:
                lines.extend([
                    f"### {score.paragraph_name}",
                    f"- **Confidence:** {score.confidence_percentage}%",
                    f"- **Level:** {score.confidence_level.value}",
                    f"- **Recommendation:** {score.recommendation}",
                    "- **Complexity Indicators:**",
                ])
                for ind in score.indicators[:5]:
                    lines.append(f"  - {ind.description} (weight: {ind.weight})")
                lines.append("")
        
        return "\n".join(lines)
