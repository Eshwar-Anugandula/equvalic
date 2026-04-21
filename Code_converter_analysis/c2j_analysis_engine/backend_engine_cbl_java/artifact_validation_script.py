#!/usr/bin/env python3
"""Validate artifact alignment for aws-mainframe-modernization-carddemo-main.

Usage:
  python artifact_validation_script.py [output_folder_name]

Example:
  python artifact_validation_script.py aws-mainframe-modernization-carddemo-main_077e132c

Default output folder: aws-mainframe-modernization-carddemo-main_2abff445

Environment:
  ARTIFACT_VR_SCORE_MODE=presence — variable registry column is 10 if count>0, else 0 (default keeps field-count formula).
"""
import json
import os
import re
import sys
from pathlib import Path
from collections import defaultdict

_BACKEND = Path(__file__).resolve().parent
_OUTPUT_FOLDER = sys.argv[1] if len(sys.argv) > 1 else "aws-mainframe-modernization-carddemo-main_2abff445"
OUTPUT_ROOT = _BACKEND / "output" / _OUTPUT_FOLDER
INPUT_ROOT = _BACKEND.parent.parent.parent / "samples_for_testing" / "aws-mainframe-modernization-carddemo-main"
ANALYSIS = OUTPUT_ROOT / "analysis"


def _variable_registry_rating(field_count: int) -> int:
    """
    Default: min(10, 6 + min(4, count // 5)).
    Set ARTIFACT_VR_SCORE_MODE=presence for 10 when count > 0 (small programs vs large).
    """
    mode = os.environ.get("ARTIFACT_VR_SCORE_MODE", "").strip().lower()
    if mode == "presence":
        return 10 if field_count > 0 else 0
    return min(10, 6 + min(4, field_count // 5))


def get_input_programs():
    cbl = list(INPUT_ROOT.rglob("*.[cC][bB][lL]")) + list(INPUT_ROOT.rglob("*.[cC][oO][bB]"))
    return sorted(set(f.stem.upper() for f in cbl))

def validate():
    input_progs = get_input_programs()
    n = len(input_progs)

    # IR
    ir_ok = []
    ir_missing = []
    for p in input_progs:
        pth = ANALYSIS / "analysis" / f"batch_{p}" / "ir" / "IR.json"
        if pth.exists():
            try:
                d = json.loads(pth.read_text(encoding="utf-8"))
                has_content = bool(d.get("program_name") or d.get("data_model") or d.get("procedures"))
                ir_ok.append((p, 10 if has_content else 7))
            except Exception:
                ir_ok.append((p, 5))
        else:
            ir_missing.append(p)
    ir_ratings = {p: r for p, r in ir_ok}
    for p in ir_missing:
        ir_ratings[p] = 0

    # Program summary
    summ_ok = []
    summ_missing = []
    for p in input_progs:
        pth = ANALYSIS / "analysis" / f"batch_{p}" / "summary" / f"{p}_program_summary.json"
        if pth.exists():
            try:
                d = json.loads(pth.read_text(encoding="utf-8"))
                has_purpose = bool(d.get("purpose") or d.get("overview"))
                summ_ok.append((p, 10 if has_purpose else 6))
            except Exception:
                summ_ok.append((p, 5))
        else:
            summ_missing.append(p)
    summ_ratings = {p: r for p, r in summ_ok}
    for p in summ_missing:
        summ_ratings[p] = 0

    # Variable registry
    vr = json.loads((ANALYSIS / "unified" / "variable_registry.json").read_text(encoding="utf-8"))
    vr_progs = set(e["program_name"] for e in vr.get("entries", []))
    vr_ratings = {}
    for p in input_progs:
        if p in vr_progs:
            cnt = sum(1 for e in vr["entries"] if e["program_name"] == p)
            vr_ratings[p] = _variable_registry_rating(cnt)
        else:
            vr_ratings[p] = 0

    # Project dependency graph
    pdg = json.loads((ANALYSIS / "analysis" / "project_dependency_graph.json").read_text(encoding="utf-8"))
    pdg_ids = {n["id"] for n in pdg.get("nodes", []) if n.get("type") in ("program", "subroutine") and n.get("ir_path")}
    pdg_ratings = {}
    for p in input_progs:
        if p in pdg_ids:
            n = next((x for x in pdg["nodes"] if x["id"] == p), None)
            has_class = bool(n and n.get("classification"))
            pdg_ratings[p] = 10 if has_class else 8
        else:
            pdg_ratings[p] = 3  # present as batch but not in graph

    # Enriched manifest - regex extract programs
    em_raw = (ANALYSIS / "unified" / "enriched_manifest.json").read_text(encoding="utf-8")
    em_progs = set(re.findall(r'"program":\s*"([A-Z0-9]+)"', em_raw))
    em_ratings = {}
    for p in input_progs:
        em_ratings[p] = 10 if p in em_progs else 2  # low if missing

    # Blueprint - has entities from copybooks and programs
    bp = json.loads((ANALYSIS / "unified" / "blueprint.json").read_text(encoding="utf-8"))
    bp_raw = json.dumps(bp)
    bp_progs = set(re.findall(r'"program":\s*"([A-Z0-9]+)"', bp_raw))
    bp_progs = bp_progs or set(re.findall(r'"source_program":\s*"([A-Z0-9]+)"', bp_raw))
    bp_ratings = {}
    for p in input_progs:
        bp_ratings[p] = 10 if p in bp_progs else 6  # blueprint has copybook entities even if program not explicit

    # Repo summary
    rs = json.loads((ANALYSIS / "unified" / "repo_summary.json").read_text(encoding="utf-8"))
    rs_progs = set()
    for cat, progs in rs.get("programs_by_category", {}).items():
        rs_progs.update(progs)
    rs_ratings = {p: 10 if p in rs_progs else 0 for p in input_progs}

    # Classification report
    cr = json.loads((ANALYSIS / "classification_report.json").read_text(encoding="utf-8"))
    cr_progs = set()
    for k, v in cr.get("programs_by_type", {}).items():
        if isinstance(v, list):
            cr_progs.update(v)
    for k, v in cr.get("programs_by_environment", {}).items():
        if isinstance(v, list):
            cr_progs.update(v)
    cr_ratings = {p: 10 if p in cr_progs else 0 for p in input_progs}

    # AST
    ast_ratings = {}
    for p in input_progs:
        pth = ANALYSIS / "analysis" / f"batch_{p}" / "ast" / f"{p}_ast.json"
        ast_ratings[p] = 10 if pth.exists() else 0

    # Preprocessed
    prep_ratings = {}
    for p in input_progs:
        pth = list((ANALYSIS / "analysis" / f"batch_{p}").glob("preprocessed/*_preprocessed.cbl"))
        prep_ratings[p] = 10 if pth else 0

    num_programs = len(input_progs)
    return {
        "input_programs": input_progs,
        "num_programs": num_programs,
        "ir": ir_ratings,
        "program_summary": summ_ratings,
        "variable_registry": vr_ratings,
        "project_dependency_graph": pdg_ratings,
        "enriched_manifest": em_ratings,
        "blueprint": bp_ratings,
        "repo_summary": rs_ratings,
        "classification_report": cr_ratings,
        "ast": ast_ratings,
        "preprocessed": prep_ratings,
        "ir_missing": ir_missing,
        "summ_missing": summ_missing,
        "pdg_missing": [p for p in input_progs if p not in pdg_ids],
        "em_missing": [p for p in input_progs if p not in em_progs],
    }


def main():
    r = validate()
    md = build_markdown(r, _OUTPUT_FOLDER)
    # Filename includes input project name + optional run suffix (e.g. _077e132c)
    report_name = f"ARTIFACT_FINDINGS_{_OUTPUT_FOLDER}.md"
    out_path = _BACKEND / "output" / report_name
    out_path.write_text(md, encoding="utf-8")
    print(f"Report written to {out_path}")


def build_markdown(r, output_folder: str):
    lines = [
        "# Artifact Alignment Findings — aws-mainframe-modernization-carddemo-main",
        "",
        "**Input:** `samples_for_testing/aws-mainframe-modernization-carddemo-main`  ",
        f"**Output:** `output/{output_folder}`  ",
        "**COBOL Programs:** " + str(r["num_programs"]) + "  ",
        "",
        "---",
        "",
        "## Executive Summary",
        "",
        "| Artifact | Avg Rating | Coverage | Status |",
        "|----------|------------|----------|--------|",
    ]
    artifacts = [
        ("IR", "ir", "batch_*/ir/IR.json"),
        ("Program Summary", "program_summary", "batch_*/summary/*_program_summary.json"),
        ("Variable Registry", "variable_registry", "unified/variable_registry.json"),
        ("Project Dependency Graph", "project_dependency_graph", "analysis/project_dependency_graph.json"),
        ("Enriched Manifest", "enriched_manifest", "unified/enriched_manifest.json"),
        ("Blueprint", "blueprint", "unified/blueprint.json"),
        ("Repo Summary", "repo_summary", "unified/repo_summary.json"),
        ("Classification Report", "classification_report", "classification_report.json"),
        ("AST", "ast", "batch_*/ast/*_ast.json"),
        ("Preprocessed Source", "preprocessed", "batch_*/preprocessed/*_preprocessed.cbl"),
    ]
    for name, key, _ in artifacts:
        ratings = r[key]
        avg = sum(ratings.values()) / len(ratings) if ratings else 0
        cov = sum(1 for v in ratings.values() if v > 0)
        num_prog = r["num_programs"]
        pct = 100 * cov / num_prog if num_prog else 0
        status = "OK" if pct >= 95 and avg >= 8 else ("Partial" if pct >= 80 else "Needs review")
        lines.append(f"| {name} | {avg:.1f}/10 | {cov}/{num_prog} ({pct:.0f}%) | {status} |")

    lines.extend([
        "",
        "---",
        "",
        "## Per-COBOL-File Artifact Ratings (Scale 1–10)",
        "",
        "| Program | IR | Summary | Var Reg | PDG | Enr Manifest | Blueprint | Repo | Class | AST | Preproc | **Avg** |",
        "|---------|----|--------|---------|-----|--------------|-----------|------|-------|-----|---------|---------|",
    ])
    for p in r["input_programs"]:
        ir = r["ir"].get(p, 0)
        summ = r["program_summary"].get(p, 0)
        vr = r["variable_registry"].get(p, 0)
        pdg = r["project_dependency_graph"].get(p, 0)
        em = r["enriched_manifest"].get(p, 0)
        bp = r["blueprint"].get(p, 0)
        rs = r["repo_summary"].get(p, 0)
        cr = r["classification_report"].get(p, 0)
        ast = r["ast"].get(p, 0)
        prep = r["preprocessed"].get(p, 0)
        avg = (ir + summ + vr + pdg + em + bp + rs + cr + ast + prep) / 10
        lines.append(f"| {p} | {ir} | {summ} | {vr} | {pdg} | {em} | {bp} | {rs} | {cr} | {ast} | {prep} | **{avg:.1f}** |")

    lines.extend([
        "",
        "---",
        "",
        "## Alignment Gaps",
        "",
    ])
    if r["ir_missing"]:
        lines.append("### IR Missing\n- " + ", ".join(r["ir_missing"]) + "\n")
    if r["summ_missing"]:
        lines.append("### Program Summary Missing\n- " + ", ".join(r["summ_missing"]) + "\n")
    if r["pdg_missing"]:
        lines.append("### Project Dependency Graph (program nodes) Missing\n- " + ", ".join(r["pdg_missing"]) + "\n")
    if r["em_missing"]:
        lines.append("### Enriched Manifest (program traceability) Missing\n- " + ", ".join(r["em_missing"][:15]))
        if len(r["em_missing"]) > 15:
            lines[-1] += f" ... +{len(r['em_missing'])-15} more"
        lines[-1] += "\n"

    lines.extend([
        "",
        "---",
        "",
        "## Other Artifacts",
        "",
        "| Artifact | Location | Notes |",
        "|----------|----------|-------|",
        "| batch_schedule.json | analysis/unified/batch_schedule.json | JCL orchestration schedule |",
        "| project_dna.json | analysis/project_dna.json | Migration metrics, complexity |",
        "| Per-batch dependency_graph | batch_*/summary/dependency_graph.json | Program-level dependencies |",
        "| IR.compact.json | batch_*/ir/IR.compact.json | Compact IR format |",
        "| dependency_graph (IR) | batch_*/ir/dependency_graph.json | IR call graph |",
        "",
        "---",
        "",
        f"*Generated by artifact validation — input: aws-mainframe-modernization-carddemo-main, output: {output_folder}*",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    main()
