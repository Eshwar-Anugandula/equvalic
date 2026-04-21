"""
Equivalic Score Validation & Tuning Framework

Phase 1: Correlation Check - Verify metrics are orthogonal
Phase 3: A/B Testing - Empirically tune weights against actual LLM conversion failures

This framework helps ground the Equivalic algorithm in real conversion data.
"""

import json
from typing import Dict, List, Any, Tuple
from pathlib import Path
import statistics


class EquivicValidationFramework:
    """Validates and tunes Equivalic Score against real conversion pipeline results"""
    
    def __init__(self):
        pass
    
    # ============ PHASE 1: CORRELATION CHECK ============
    
    def export_metrics_for_correlation(
        self,
        program_metrics: List[Dict[str, Any]],
        output_csv: Path
    ) -> None:
        """
        Export raw metrics to CSV for correlation analysis.
        
        Input: List of {cc, halstead, heuristic, equivalic_score, loc, program_name}
        Output: CSV suitable for R/Python correlation matrix
        
        Usage:
            framework.export_metrics_for_correlation(
                programs_with_metrics,
                Path("correlation_analysis.csv")
            )
        """
        import csv
        
        with open(output_csv, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'program_name',
                'cyclomatic_raw',
                'halstead_raw',
                'heuristic_raw',
                'loc',
                'cyclomatic_norm',
                'halstead_norm',
                'heuristic_norm',
                'equivalic_score'
            ])
            writer.writeheader()
            
            for metric in program_metrics:
                complexity = metric.get('complexity_metrics', {})
                writer.writerow({
                    'program_name': metric.get('program_name'),
                    'cyclomatic_raw': complexity.get('cyclomatic', {}).get('raw_value'),
                    'halstead_raw': complexity.get('halstead', {}).get('raw_value'),
                    'heuristic_raw': complexity.get('heuristic', {}).get('raw_value'),
                    'loc': metric.get('lines_of_code'),
                    'cyclomatic_norm': complexity.get('cyclomatic', {}).get('normalized_score'),
                    'halstead_norm': complexity.get('halstead', {}).get('normalized_score'),
                    'heuristic_norm': complexity.get('heuristic', {}).get('normalized_score'),
                    'equivalic_score': complexity.get('equivalic', {}).get('equivalic_score'),
                })
    
    def print_correlation_guide(self) -> str:
        """
        Print Python code to calculate correlation matrix.
        Users can copy-paste this into Python REPL or Jupyter.
        """
        return """
# PHASE 1: Correlation Matrix (Python/Pandas)
# Copy this into Python/Jupyter after export_metrics_for_correlation()

import pandas as pd
import numpy as np
from scipy.stats import pearsonr

df = pd.read_csv('correlation_analysis.csv')

# Calculate pairwise correlations
metrics = ['cyclomatic_norm', 'halstead_norm', 'heuristic_norm']
correlation_matrix = df[metrics].corr()

print("=== CORRELATION MATRIX ===")
print(correlation_matrix)
print()

# Detailed analysis
print("=== INTERPRETATION ===")
for i, m1 in enumerate(metrics):
    for m2 in metrics[i+1:]:
        corr, p_value = pearsonr(df[m1], df[m2])
        print(f"{m1} vs {m2}: {corr:.3f} (p={p_value:.4f})")
        if abs(corr) < 0.5:
            print("  → GOOD: These metrics measure different things!")
        elif abs(corr) < 0.7:
            print("  → OK: Some overlap, but acceptable")
        else:
            print("  → BAD: This metric is redundant (>0.7 correlation)")

# Heatmap visualization (requires matplotlib/seaborn)
import matplotlib.pyplot as plt
import seaborn as sns

plt.figure(figsize=(8,6))
sns.heatmap(correlation_matrix, annot=True, cmap='RdYlGn_r', center=0, vmin=-1, vmax=1)
plt.title('Complexity Metrics Correlation Matrix')
plt.tight_layout()
plt.savefig('correlation_heatmap.png', dpi=150)
plt.show()
"""
    
    # ============ PHASE 3: A/B TESTING ============
    
    def setup_ab_test_variants(self) -> Dict[str, Dict[str, float]]:
        """
        Define weight variants for A/B testing.
        
        You'll run 50 programs through each variant and measure:
        - Actual compilation success rate (Gate D)
        - Token count consumed
        - Number of auto-healing loops triggered
        
        The variant with best prediction accuracy wins.
        """
        return {
            "variant_a_cc_heavy": {
                "cyclomatic": 0.40,      # Assumes branching confuses LLM most
                "halstead": 0.15,
                "heuristic": 0.20,
                "anti_pattern": 0.25,
                "hypothesis": "Cyclomatic complexity is the strongest predictor of LLM failure"
            },
            "variant_b_heuristic_heavy": {
                "cyclomatic": 0.20,
                "halstead": 0.15,
                "heuristic": 0.40,       # Your custom COBOL penalties dominate
                "anti_pattern": 0.25,
                "hypothesis": "Custom COBOL patterns (ALTER, GO TO, etc.) are the real conversion killers"
            },
            "variant_c_balanced": {
                "cyclomatic": 0.25,      # Current production weights
                "halstead": 0.20,
                "heuristic": 0.30,
                "anti_pattern": 0.25,
                "hypothesis": "Balanced approach captures all three dimensions"
            },
            "variant_d_ap_heavy": {
                "cyclomatic": 0.15,
                "halstead": 0.15,
                "heuristic": 0.25,
                "anti_pattern": 0.45,    # Anti-patterns are nearly half the score
                "hypothesis": "COBOL anti-patterns are 80% of the problem"
            }
        }
    
    def track_conversion_result(
        self,
        program_name: str,
        equivalic_score: float,
        tshirt_size: str,
        # Actual results from conversion pipeline
        actual_outcome: str,  # 'SUCCESS', 'SYNTAX_ERROR', 'COMPILATION_FAILURE', 'TIMEOUT'
        tokens_consumed: int,
        healing_loops: int,
        # Optional
        failure_reason: str = None,
        notes: str = None
    ) -> Dict[str, Any]:
        """
        Record actual conversion result for model validation.
        Used to calculate prediction accuracy of each weight variant.
        
        After collecting 50 programs, calculate:
            accuracy = (correct_predictions / total) * 100
            
        Example:
            if equivalic_score <= 30 (AUTOMATED) and actual == SUCCESS: correct++
            if equivalic_score >= 86 (CRITICAL) and actual == FAILURE: correct++
        """
        return {
            "program": program_name,
            "predicted": {
                "equivalic_score": equivalic_score,
                "tshirt_size": tshirt_size,
                "expected_outcome": self._map_tshirt_to_expected_outcome(tshirt_size)
            },
            "actual": {
                "outcome": actual_outcome,
                "tokens_consumed": tokens_consumed,
                "healing_loops": healing_loops,
                "failure_reason": failure_reason,
                "notes": notes
            },
            "prediction_accuracy": self._score_prediction(
                expected=self._map_tshirt_to_expected_outcome(tshirt_size),
                actual=actual_outcome
            ),
            "token_efficiency": tokens_consumed  # Lower is better
        }
    
    def _map_tshirt_to_expected_outcome(self, tshirt: str) -> str:
        """Map T-shirt size to expected conversion outcome"""
        mapping = {
            "AUTOMATED": "SUCCESS",
            "STANDARD": "SUCCESS",
            "COMPLEX": "RECOVERY_NEEDED",  # May fail but recoverable with healing loops
            "CRITICAL_RISK": "FAILURE"
        }
        return mapping.get(tshirt, "UNKNOWN")
    
    def _score_prediction(self, expected: str, actual: str) -> float:
        """Score prediction accuracy"""
        score_map = {
            ("SUCCESS", "SUCCESS"): 1.0,
            ("SUCCESS", "SYNTAX_ERROR"): 0.8,  # Partial credit
            ("SUCCESS", "COMPILATION_FAILURE"): 0.5,
            ("RECOVERY_NEEDED", "SUCCESS"): 0.9,
            ("RECOVERY_NEEDED", "RECOVERY_NEEDED"): 1.0,
            ("RECOVERY_NEEDED", "COMPILATION_FAILURE"): 0.7,
            ("FAILURE", "COMPILATION_FAILURE"): 1.0,
            ("FAILURE", "RECOVERY_NEEDED"): 0.8,
            ("FAILURE", "SUCCESS"): 0.2,  # Severely wrong
        }
        return score_map.get((expected, actual), 0)
    
    def calculate_ab_test_results(
        self,
        test_results: List[Dict[str, Any]],
        variant_name: str
    ) -> Dict[str, Any]:
        """
        Analyze A/B test results for a variant.
        
        Returns:
            accuracy, avg_token_cost, failure_rate by T-shirt category
        """
        automated = [r for r in test_results if r['predicted']['tshirt_size'] == 'AUTOMATED']
        standard = [r for r in test_results if r['predicted']['tshirt_size'] == 'STANDARD']
        complex_progs = [r for r in test_results if r['predicted']['tshirt_size'] == 'COMPLEX']
        critical = [r for r in test_results if r['predicted']['tshirt_size'] == 'CRITICAL_RISK']
        
        def category_stats(programs):
            if not programs:
                return {}
            return {
                "count": len(programs),
                "accuracy": statistics.mean([p['prediction_accuracy'] for p in programs]),
                "avg_tokens": statistics.mean([p['actual']['tokens_consumed'] for p in programs]),
                "failure_rate": len([p for p in programs if p['actual']['outcome'] == 'FAILURE']) / len(programs)
            }
        
        return {
            "variant": variant_name,
            "overall": {
                "total_programs_tested": len(test_results),
                "overall_accuracy": statistics.mean([r['prediction_accuracy'] for r in test_results]),
                "avg_token_cost": statistics.mean([r['actual']['tokens_consumed'] for r in test_results]),
                "total_failures": len([r for r in test_results if r['actual']['outcome'] == 'FAILURE'])
            },
            "by_category": {
                "wave_1_automated": category_stats(automated),
                "wave_2_standard": category_stats(standard),
                "wave_3_complex": category_stats(complex_progs),
                "wave_4_critical": category_stats(critical)
            },
            "ranking_score": self._calculate_ranking_score(test_results)
        }
    
    def _calculate_ranking_score(self, test_results: List[Dict[str, Any]]) -> float:
        """
        Calculate overall quality score for variants.
        Composite of: accuracy * 0.4 + token_efficiency * 0.3 + failure_prediction * 0.3
        
        Higher is better.
        """
        accuracy = statistics.mean([r['prediction_accuracy'] for r in test_results])
        
        # Token efficiency: target is 2500 tokens avg, penalize if higher
        avg_tokens = statistics.mean([r['actual']['tokens_consumed'] for r in test_results])
        token_score = min(1.0, 2500 / max(avg_tokens, 1))  # Capped at 1.0
        
        # Failure prediction: we want low false positives (saying CRITICAL when it's STANDARD)
        false_positives = len([
            r for r in test_results 
            if r['predicted']['tshirt_size'] == 'CRITICAL_RISK' and r['actual']['outcome'] == 'SUCCESS'
        ])
        fp_rate = false_positives / len(test_results) if test_results else 0
        failure_score = 1.0 - fp_rate
        
        ranking = (accuracy * 0.4) + (token_score * 0.3) + (failure_score * 0.3)
        return round(ranking, 3)
    
    def _validate_tuning_complete(self, ab_test_results: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """
        Determine which variant is best and recommend for production.
        """
        variants_ranked = sorted(
            ab_test_results.items(),
            key=lambda x: x[1]['ranking_score'],
            reverse=True
        )
        
        best_variant = variants_ranked[0]
        
        return {
            "best_variant": best_variant[0],
            "score": best_variant[1]['ranking_score'],
            "recommendation": f"Move {best_variant[0]} weights to production",
            "ranking": [{"variant": name, "score": data['ranking_score']} for name, data in variants_ranked]
        }


# ============ EXAMPLE: How to use this framework ============

if __name__ == "__main__":
    framework = EquivicValidationFramework()
    
    print("=" * 70)
    print("PHASE 1: CORRELATION CHECK")
    print("=" * 70)
    print(framework.print_correlation_guide())
    print()
    
    print("=" * 70)
    print("PHASE 3: A/B TEST VARIANTS")
    print("=" * 70)
    print("Available variants:")
    for variant_name, weights in framework.setup_ab_test_variants().items():
        print(f"\n{variant_name}:")
        for metric, weight in weights.items():
            if metric != "hypothesis":
                print(f"  {metric}: {weight}")
        print(f"  Hypothesis: {weights.get('hypothesis')}")
    
    print("\n" + "=" * 70)
    print("EXPECTED WORKFLOW")
    print("=" * 70)
    print("""
    1. Export metrics: framework.export_metrics_for_correlation(programs, 'metrics.csv')
    2. Run correlation analysis in Python/R
    3. For each variant:
       - Run 50 programs through conversion pipeline
       - Track: outcome, tokens, healing loops
       - Call: framework.track_conversion_result(...) for each
       - Analyze: framework.calculate_ab_test_results(results, variant_name)
    4. Compare ranking_score across variants
    5. Deploy highest-scoring weights to production
    6. Monitor: Correlate equivalic_score with actual token cost over time
    """)
