#!/usr/bin/env python3
"""
Check whether BMS map field names (from analysis engine bms_maps.json) align with
program/IR field names (from IR.json data_model). Used to validate that REST
mapping (BMS DTO <-> ProgramContext) will work without a manual field mapping.

Usage:
  python scripts/check_bms_ir_field_alignment.py <artifacts_dir> [program_name]

Example:
  python scripts/check_bms_ir_field_alignment.py /path/to/code_wiki_artifacts_xxx INQONLN
"""

import json
import sys
from pathlib import Path

# Allow running from repo root or from backend_conversion_engine
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.naming_utils import NamingUtils


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, "r") as f:
        return json.load(f)


def ir_field_names_java(ir_data: dict) -> set:
    """Extract all Java-style (camelCase) field names from IR data_model (WORKING-STORAGE + LINKAGE)."""
    naming = NamingUtils()
    out = set()
    for rec in (ir_data.get("data_model") or {}).get("records") or []:
        section = (rec.get("metadata") or {}).get("section", "")
        if section not in ("WORKING-STORAGE", "LINKAGE"):
            continue
        for field in rec.get("fields") or []:
            name = field.get("name") or field.get("java_name")
            if name:
                java = field.get("java_name") or naming.to_camel_case(name)
                out.add(java)
    return out


def bms_field_names_java(bms_maps: dict) -> dict:
    """
    Return map_name -> set of Java-style field names.
    Handles both list of strings and list of dicts with 'name'.
    """
    naming = NamingUtils()
    result = {}
    for ms in (bms_maps.get("mapsets") or bms_maps.get("maps") or []):
        for m in (ms.get("maps") or ms.get("map_list") or []):
            if not isinstance(m, dict):
                continue
            map_name = (m.get("name") or m.get("map") or "").strip()
            if not map_name:
                continue
            fields = set()
            for f in (m.get("fields") or []):
                if isinstance(f, str):
                    fields.add(naming.to_camel_case(f.strip()))
                elif isinstance(f, dict):
                    name = (f.get("name") or f.get("field_name") or "").strip()
                    if name:
                        fields.add(naming.to_camel_case(name))
            result[map_name] = fields
    return result


def main():
    if len(sys.argv) < 2:
        print("Usage: check_bms_ir_field_alignment.py <artifacts_dir> [program_name]")
        sys.exit(1)
    artifacts_dir = Path(sys.argv[1])
    program_name = (sys.argv[2] or "INQONLN").strip()

    bms_path = artifacts_dir / "unified" / "bms_maps.json"
    bms_maps = load_json(bms_path)
    bms_by_map = bms_field_names_java(bms_maps)

    ir_path = artifacts_dir / "analysis" / f"batch_{program_name}" / "ir" / "IR.json"
    if not ir_path.exists():
        ir_path = artifacts_dir / "analysis" / f"batch_{program_name.upper()}" / "ir" / "IR.json"
    ir_data = load_json(ir_path)
    if not ir_data:
        print(f"IR not found for program: {program_name} at {ir_path}")
        sys.exit(2)

    ir_names = ir_field_names_java(ir_data)
    print("=" * 60)
    print("BMS vs IR field name alignment")
    print("=" * 60)
    print(f"Artifacts dir: {artifacts_dir}")
    print(f"Program:      {program_name}")
    print(f"IR fields (Java): {len(ir_names)}")
    print()

    if not bms_by_map:
        print("No BMS maps found in unified/bms_maps.json")
        sys.exit(0)

    any_match = False
    for map_name, bms_names in bms_by_map.items():
        overlap = ir_names & bms_names
        only_bms = bms_names - ir_names
        only_ir = ir_names & bms_names  # same as overlap here; only_ir meaning "in IR and relevant"
        only_bms_relevant = bms_names - ir_names
        print(f"Map: {map_name}")
        print(f"  BMS fields (Java): {sorted(bms_names)}")
        print(f"  In common with IR:  {sorted(overlap) if overlap else '(none)'}")
        print(f"  Only in BMS (no IR match): {sorted(only_bms_relevant) if only_bms_relevant else '(none)'}")
        if overlap:
            any_match = True
        print()
    if not any_match:
        print("Conclusion: BMS field names do NOT match program/IR field names.")
        print("REST mapping (BMS DTO <-> ProgramContext) will have no effect unless")
        print("the analysis engine outputs the same names for BMS as in commarea/copybook,")
        print("or you add a BMS field -> program field mapping.")
    else:
        print("Conclusion: Some BMS fields match IR; mapping may work for those fields only.")
    print("=" * 60)


if __name__ == "__main__":
    main()
