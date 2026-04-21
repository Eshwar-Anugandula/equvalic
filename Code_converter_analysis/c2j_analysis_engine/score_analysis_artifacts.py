#!/usr/bin/env python3
"""
Score Analysis Artifacts

Aggregates and reports scores for analysis output across projects (test1, test2, etc.).
Pulls from: project_dna.json, wave_plan.json, risk_assessment, IR.json (equivalic/complexity).
Adds artifact completeness: programs with IR / total programs in sources.
"""

import json
import os
from pathlib import Path
from collections import defaultdict

OUTPUT_BASE = Path(__file__).resolve().parent / "backend_engine_cbl_java" / "output"


def find_projects():
    """Discover analysis project folders (test1, test2, test1_31bd6547, etc.)."""
    if not OUTPUT_BASE.exists():
        return []
    projects = []
    for d in OUTPUT_BASE.iterdir():
        if d.is_dir():
            dna = d / "analysis" / "project_dna.json"
            if dna.exists():
                projects.append(d.name)
    return sorted(projects)


def count_source_programs(project_dir: Path) -> int:
    """Count .cbl files in sources/ that are COBOL programs (exclude .o, etc.)."""
    sources_dir = project_dir / "sources"
    if not sources_dir.exists():
        return 0
    count = 0
    for f in sources_dir.rglob("*.cbl"):
        count += 1
    return count


def get_programs_with_ir(project_dir: Path) -> list:
    """List program names that have IR (batch_*/ir/IR.json)."""
    analysis_dir = project_dir / "analysis" / "analysis"
    if not analysis_dir.exists():
        return []
    programs = []
    for d in analysis_dir.iterdir():
        if d.is_dir() and d.name.startswith("batch_"):
            ir_path = d / "ir" / "IR.json"
            if ir_path.exists():
                prog = d.name.replace("batch_", "")
                programs.append(prog)
    return programs


def load_project_dna(project_dir: Path) -> dict | None:
    p = project_dir / "analysis" / "project_dna.json"
    if not p.exists():
        return None
    with open(p) as f:
        return json.load(f)


def load_wave_plan(project_dir: Path) -> dict | None:
    p = project_dir / "analysis" / "wave_plan.json"
    if not p.exists():
        return None
    with open(p) as f:
        return json.load(f)


def load_latest_risk_assessment(project_dir: Path) -> dict | None:
    hist = project_dir / "analysis" / "risk_assessment_history"
    if not hist.exists():
        return None
    files = sorted(hist.glob("assessment_*.json"), key=os.path.getmtime, reverse=True)
    if not files:
        return None
    with open(files[0]) as f:
        return json.load(f)


def load_analysis_cache(project_dir: Path) -> dict | None:
    p = project_dir / "analysis" / "analysis_cache.json"
    if not p.exists():
        return None
    with open(p) as f:
        return json.load(f)


def get_ir_equivalic_scores(project_dir: Path) -> dict[str, float]:
    """Extract equivalic_score per program from IR.json."""
    scores = {}
    analysis_dir = project_dir / "analysis" / "analysis"
    if not analysis_dir.exists():
        return scores
    for d in analysis_dir.iterdir():
        if d.is_dir() and d.name.startswith("batch_"):
            ir_path = d / "ir" / "IR.json"
            if ir_path.exists():
                with open(ir_path) as f:
                    ir = json.load(f)
                meta = ir.get("metadata", {})
                compl = meta.get("complexity", {})
                equiv = compl.get("equivalic", {})
                sc = equiv.get("equivalic_score")
                if sc is not None:
                    prog = d.name.replace("batch_", "")
                    scores[prog] = float(sc)
    return scores


def score_project(project_name: str) -> dict:
    """Compute scores for one project."""
    project_dir = OUTPUT_BASE / project_name
    if not project_dir.exists():
        return {"error": "Path not found"}

    total_programs = count_source_programs(project_dir)
    programs_with_ir = get_programs_with_ir(project_dir)
    ir_count = len(programs_with_ir)

    # Artifact completeness: % of programs that got full IR
    completeness = (ir_count / total_programs * 100) if total_programs > 0 else 0.0

    dna = load_project_dna(project_dir)
    wave = load_wave_plan(project_dir)
    risk = load_latest_risk_assessment(project_dir)
    equiv_scores = get_ir_equivalic_scores(project_dir)

    result = {
        "project": project_name,
        "source_programs": total_programs,
        "programs_with_ir": ir_count,
        "programs_list": programs_with_ir,
        "artifact_completeness_pct": round(completeness, 1),
        "quality_score": None,
        "complexity_score": None,
        "equivalic_scores": equiv_scores,
        "equivalic_avg": None,
        "wave_aggregate_risk": None,
    }

    if dna:
        hm = dna.get("hero_metrics", {})
        result["complexity_score"] = hm.get("complexity_score")
        bi = dna.get("business_impact", {})
        mr = bi.get("modernization_readiness", {})
        result["quality_score"] = mr.get("quality_score")

    if risk:
        result["quality_score"] = result["quality_score"] or risk.get("quality_score")

    if equiv_scores:
        result["equivalic_avg"] = round(sum(equiv_scores.values()) / len(equiv_scores), 1)

    if wave:
        waves = wave.get("waves", [])
        risks = []
        for w in waves:
            for p in w.get("programs", []):
                rs = p.get("equivalic_score")
                if rs is not None:
                    risks.append(rs)
        if risks:
            result["wave_aggregate_risk"] = round(sum(risks) / len(risks), 1)

    return result


def main():
    projects = find_projects()
    if not projects:
        print("No analysis projects found under", OUTPUT_BASE)
        return

    print("=" * 100)
    print("ANALYSIS ARTIFACT SCORES")
    print("=" * 100)
    print(f"{'PROJECT':<20} {'SRC':<6} {'IR':<6} {'COMPL%':<8} {'QUALITY':<10} {'EQUIV AVG':<12} {'PROGRAMS WITH IR'}")
    print("-" * 100)

    rows = []
    for proj in projects:
        r = score_project(proj)
        if "error" in r:
            print(f"{proj:<20} ERROR: {r['error']}")
            continue
        comp = f"{r['artifact_completeness_pct']:.1f}%"
        qual = str(r["quality_score"]) if r["quality_score"] is not None else "-"
        equiv = str(r["equivalic_avg"]) if r["equivalic_avg"] is not None else "-"
        progs = ", ".join(r["programs_list"]) if r["programs_list"] else "(none)"
        print(f"{r['project']:<20} {r['source_programs']:<6} {r['programs_with_ir']:<6} {comp:<8} {qual:<10} {equiv:<12} {progs}")
        rows.append(r)

    print("=" * 100)

    # Overall summary
    if rows:
        complete = [r for r in rows if r["artifact_completeness_pct"] >= 99]
        partial = [r for r in rows if 0 < r["artifact_completeness_pct"] < 99]
        missing = [r for r in rows if r["artifact_completeness_pct"] == 0 and r["source_programs"] > 0]
        print("\nSUMMARY:")
        print(f"  Projects with full IR coverage (100%): {len(complete)}")
        print(f"  Projects with partial IR:             {len(partial)}")
        print(f"  Projects with no IR for callers:      {len(missing)}")
        if partial or missing:
            print("\n  ⚠️  Caller programs (MAINPROG, DATEDAYS) often missing IR - pipeline processes leaf programs only.")


if __name__ == "__main__":
    main()
