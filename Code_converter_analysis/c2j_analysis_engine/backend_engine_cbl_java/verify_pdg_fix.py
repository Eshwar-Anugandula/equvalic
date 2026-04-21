#!/usr/bin/env python3
"""Verify PDG fix: CBACT04C, CBTRN02C, COACTUPC, COTRTUPC should be type program/subroutine."""
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
OUTPUT = BACKEND / "output" / "aws-mainframe-modernization-carddemo-main_2abff445"
ANALYSIS = OUTPUT / "analysis"

def main():
    # Find all IR.json files
    ir_paths = list((ANALYSIS / "analysis").glob("batch_*/ir/IR.json"))
    if not ir_paths:
        print("No IR files found at", ANALYSIS / "analysis")
        return 1

    sys.path.insert(0, str(BACKEND))
    from modules.batch.services.cross_file_dependency_resolver import CrossFileDependencyResolver

    resolver = CrossFileDependencyResolver()
    result = resolver.resolve_dependencies(
        ir_paths=[Path(p) for p in ir_paths],
        output_dir=ANALYSIS / "analysis",
        discovered_copybooks=[],
        failed_programs=[],
    )

    if not result.get("success"):
        print("Resolve failed:", result.get("error"))
        return 1

    graph_path = Path(result.get("dependency_graph_path", ""))
    if not graph_path.exists():
        graph_path = ANALYSIS / "analysis" / "project_dependency_graph.json"
    data = json.loads(graph_path.read_text(encoding="utf-8"))

    targets = {"CBACT04C", "CBTRN02C", "COACTUPC", "COTRTUPC"}
    ok = []
    bad = []
    for n in data.get("nodes", []):
        if n["id"] in targets:
            t = n.get("type", "")
            if t in ("program", "subroutine"):
                ok.append((n["id"], t))
            else:
                bad.append((n["id"], t))

    print("PDG Fix Verification:")
    for pid, t in ok:
        print(f"  OK  {pid}: type={t}")
    for pid, t in bad:
        print(f"  BAD {pid}: type={t} (expected program/subroutine)")

    if bad:
        print("VERIFICATION FAILED")
        return 1
    print("VERIFICATION PASSED: All 4 programs typed as program/subroutine")
    return 0

if __name__ == "__main__":
    sys.exit(main())
