"""
CICS CSD Parser

Lightweight parser for CICS resource definition files (.csd).
Extracts DEFINE TRANSACTION, PROGRAM, MAPSET, FILE, DB2ENTRY (and related).
"""
from pathlib import Path
import json
import re
from typing import Dict, Any, List
from utils.system_logging import SystemLogger

logger = SystemLogger("services.cics_csd_parser")

# DEFINE TYPE(NAME) or DEFINE TYPE ( NAME ) - type and name on same line
RE_DEFINE = re.compile(r"DEFINE\s+(\w+)\s*\(\s*(\w+)\s*\)", re.IGNORECASE)
# Attribute KEY(VALUE) - continuation lines
RE_ATTR = re.compile(r"(\w+)\s*\(\s*([^)]+)\s*\)", re.IGNORECASE)


def _parse_csd_content(text: str) -> Dict[str, Any]:
    """Parse DEFINE blocks and collect transactions, programs, mapsets, files, db2_entries."""
    transactions: List[Dict[str, Any]] = []
    programs: List[Dict[str, Any]] = []
    mapsets: List[str] = []
    files: List[Dict[str, Any]] = []
    db2_entries: List[Dict[str, Any]] = []

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = RE_DEFINE.search(line)
        if not m:
            i += 1
            continue
        def_type = m.group(1).upper()
        def_name = m.group(2)
        attrs: Dict[str, str] = {}
        i += 1
        while i < len(lines):
            cont = lines[i].strip()
            if not cont or cont.startswith("*"):
                i += 1
                continue
            if RE_DEFINE.search(cont):
                break
            for am in RE_ATTR.finditer(cont):
                attrs[am.group(1).upper()] = am.group(2).strip()
            i += 1

        if def_type == "TRANSACTION":
            transactions.append({
                "name": def_name,
                "program": attrs.get("PROGRAM", ""),
                **{k.lower(): v for k, v in attrs.items() if k != "PROGRAM"},
            })
        elif def_type == "PROGRAM":
            programs.append({"name": def_name, **{k.lower(): v for k, v in attrs.items()}})
        elif def_type == "MAPSET":
            mapsets.append(def_name)
        elif def_type == "FILE":
            files.append({
                "name": def_name,
                "dsname": attrs.get("DSNAME", ""),
                **{k.lower(): v for k, v in attrs.items() if k != "DSNAME"},
            })
        elif def_type == "DB2ENTRY":
            db2_entries.append({
                "name": def_name,
                "plan": attrs.get("PLAN", ""),
                **{k.lower(): v for k, v in attrs.items() if k != "PLAN"},
            })

    return {
        "transactions": transactions,
        "programs": programs,
        "mapsets": mapsets,
        "files": files,
        "db2_entries": db2_entries,
    }


def parse_csd_files(csd_paths: List[Path], output_path: Path) -> Dict[str, Any]:
    """
    Parse all .csd files and merge into one structure; write cics_resources.json.
    Returns { "success": bool, "path": str, "data": dict, "error": optional str }
    """
    merged: Dict[str, Any] = {
        "transactions": [],
        "programs": [],
        "mapsets": [],
        "files": [],
        "db2_entries": [],
    }
    seen_mapsets: set = set()
    for p in csd_paths:
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
            data = _parse_csd_content(text)
            merged["transactions"].extend(data["transactions"])
            merged["programs"].extend(data["programs"])
            for m in data["mapsets"]:
                if m not in seen_mapsets:
                    seen_mapsets.add(m)
                    merged["mapsets"].append(m)
            merged["files"].extend(data["files"])
            merged["db2_entries"].extend(data["db2_entries"])
        except Exception as e:
            logger.warning(f"Could not parse CSD {p}: {e}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2)
        return {"success": True, "path": str(output_path), "data": merged}
    except Exception as e:
        logger.error(f"Failed to write cics_resources.json: {e}", exc_info=True)
        return {"success": False, "path": str(output_path), "data": merged, "error": str(e)}
