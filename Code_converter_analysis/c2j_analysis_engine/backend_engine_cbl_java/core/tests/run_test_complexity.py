#!/usr/bin/env python3
"""Runnable test: exercise Primitives → Analyzer → Equivalic pipeline."""
import sys
import json
from pathlib import Path


def main():
    repo_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root))

    # ── Import all three layers ──
    try:
        from core.complexity_primitives import ComplexityPrimitives, PrimitiveResult
        from core.complexity_analyzer import ComplexityAnalyzer
        from core.equivalic_complexity_score import EquivicComplexityScore
    except Exception as e:
        print("IMPORT_ERROR", e)
        sys.exit(2)

    # Minimal IR with one IF and a nested PERFORM
    ir = {
        "control_flow": {
            "paragraphs": [
                {
                    "statements": [
                        {
                            "stype": "IF",
                            "verb": "IF",
                            "nested": [
                                {"stype": "PERFORM", "verb": "PERFORM"}
                            ],
                        }
                    ]
                }
            ]
        },
        "metadata": {"sql_statements": [], "cics_commands": []},
        "io": {"files": []},
        "external_references": [],
    }

    source = """IDENTIFICATION DIVISION.
    PROCEDURE DIVISION.
    IF A = B
        PERFORM PARA-1
    END-IF
    """

    # ── Layer 1: Primitives extraction ──
    try:
        primitives = ComplexityPrimitives.extract(ir, source)
    except Exception as e:
        print("PRIMITIVE_EXTRACTION_ERROR", e)
        sys.exit(3)

    assert isinstance(primitives, PrimitiveResult), f"Expected PrimitiveResult, got {type(primitives)}"

    # One IF → one decision point (ELSE must NOT be counted)
    assert primitives.decision_point_count == 1, (
        f"Expected 1 decision point (1 IF), got {primitives.decision_point_count}"
    )

    # Operators must be a list (not set) — duplicates preserved
    assert isinstance(primitives.operator_occurrences, list), "Operators must be a list"
    assert isinstance(primitives.operand_occurrences, list), "Operands must be a list"

    # Halstead properties
    assert primitives.N1 >= 0 and primitives.n1 >= 0, "N1/n1 must be non-negative"
    assert primitives.N2 >= 0 and primitives.n2 >= 0, "N2/n2 must be non-negative"
    assert primitives.N1 >= primitives.n1, "N1 (total) >= n1 (distinct)"
    assert primitives.N2 >= primitives.n2, "N2 (total) >= n2 (distinct)"

    # LOC from source
    assert primitives.loc > 0, f"LOC must be > 0, got {primitives.loc}"

    # ── Layer 2: Derived metrics ──
    analyzer = ComplexityAnalyzer()

    cc = analyzer.calculate_cyclomatic(primitives)
    assert cc == 2.0, f"Expected CC=2.0 (1 base + 1 IF), got {cc}"

    halstead = analyzer.calculate_halstead_volume(primitives)
    assert isinstance(halstead, float) and halstead >= 1.0, f"Halstead Volume must be >= 1, got {halstead}"

    heuristic = analyzer.calculate_heuristic(primitives)
    assert isinstance(heuristic, float) and heuristic >= 1.0, f"Heuristic must be >= 1, got {heuristic}"

    mi = analyzer.calculate_maintainability_index(cc, halstead, primitives.loc)
    assert 0 <= mi <= 100, f"MI must be 0-100, got {mi}"

    # ── Full pipeline (backward-compatible entry point) ──
    try:
        metrics = analyzer.calculate_all_metrics(ir, source_code=source)
    except Exception as e:
        print("RUNTIME_ERROR", e)
        sys.exit(4)

    expected_keys = [
        "cyclomatic", "halstead", "heuristic",
        "composite_score", "maintainability", "equivalic",
    ]
    missing = [k for k in expected_keys if k not in metrics]
    if missing:
        print("MISSING_KEYS", missing)
        print(json.dumps(metrics, indent=2))
        sys.exit(5)

    # Validate capped flag in each metric
    for name in ["cyclomatic", "halstead", "heuristic"]:
        assert "capped" in metrics[name], f"Missing 'capped' flag in {name}"
        assert isinstance(metrics[name]["capped"], bool), f"'capped' must be bool in {name}"

    # CC value check
    assert metrics["cyclomatic"]["raw_value"] == 2.0, (
        f"CC raw_value expected 2.0, got {metrics['cyclomatic']['raw_value']}"
    )

    # MI range check
    mi_val = metrics["maintainability"]["maintainability_index"]
    assert 0 <= mi_val <= 100, f"MI must be 0-100, got {mi_val}"

    # Equivalic score check
    eq = metrics["equivalic"]
    assert "equivalic_score" in eq, "Missing equivalic_score"
    assert "tshirt_size" in eq, "Missing tshirt_size"
    assert "conversion_risk" in eq, "Missing conversion_risk"
    assert "estimated_effort" in eq, "Missing estimated_effort"

    print("TEST_OK")
    print(json.dumps(metrics, indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
