"""
CICS IR Extractor

Infers CICS resources (transactions, programs, files, maps) from EXEC CICS
in IR when no CSD files are provided.
"""
import json
import re
from pathlib import Path
from typing import Dict, Any, List, Optional
from utils.system_logging import SystemLogger

logger = SystemLogger("services.cics_ir_extractor")

# Patterns for EXEC CICS resource extraction
RE_TRANSID = re.compile(r"TRANSID\s*\(\s*['\"]?([A-Z0-9_-]+)['\"]?", re.IGNORECASE)
RE_PROGRAM = re.compile(r"PROGRAM\s*\(\s*['\"]?([A-Z0-9_-]+)['\"]?", re.IGNORECASE)
RE_FILE = re.compile(r"FILE\s*\(\s*['\"]?([A-Z0-9_-]+)['\"]?", re.IGNORECASE)
RE_MAP = re.compile(r"MAP\s*\(\s*['\"]?([A-Z0-9_-]+)['\"]?", re.IGNORECASE)
RE_MAPSET = re.compile(r"MAPSET\s*\(\s*['\"]?([A-Z0-9_-]+)['\"]?", re.IGNORECASE)


def _extract_from_sql(sql_text: str) -> Dict[str, List[str]]:
    """Extract CICS resource names from EXEC CICS SQL text."""
    if not sql_text:
        return {}
    up = (sql_text or "").upper()
    if "EXEC CICS" not in up and "CICS_" not in up:
        return {}

    result: Dict[str, List[str]] = {"transactions": [], "programs": [], "files": [], "maps": [], "mapsets": []}
    for m in RE_TRANSID.finditer(sql_text):
        result["transactions"].append(m.group(1).upper())
    for m in RE_PROGRAM.finditer(sql_text):
        result["programs"].append(m.group(1).upper())
    for m in RE_FILE.finditer(sql_text):
        result["files"].append(m.group(1).upper())
    for m in RE_MAP.finditer(sql_text):
        result["maps"].append(m.group(1).upper())
    for m in RE_MAPSET.finditer(sql_text):
        result["mapsets"].append(m.group(1).upper())
    return result


def extract_cics_resources_from_ir(ir_files: Dict[str, Path]) -> Dict[str, Any]:
    """
    Extract CICS resources from IR metadata.dialects.cics and sql_statements.

    Args:
        ir_files: Dict mapping program_name -> path to IR.json

    Returns:
        { "transactions": [...], "programs": [...], "files": [...], "maps": [...], "mapsets": [], "source": "inferred" }
    """
    transactions: List[Dict] = []
    programs: List[Dict] = []
    files: List[Dict] = []
    mapsets: List[str] = []
    seen_t: set = set()
    seen_p: set = set()
    seen_f: set = set()
    seen_m: set = set()

    for program_name, ir_path in (ir_files or {}).items():
        if not ir_path or not Path(ir_path).exists():
            continue
        try:
            with open(ir_path, "r", encoding="utf-8") as f:
                ir_data = json.load(f)
        except Exception as e:
            logger.warning(f"Could not load IR {ir_path}: {e}")
            continue

        metadata = ir_data.get("metadata") or {}
        dialects = metadata.get("dialects") or {}
        cics = dialects.get("cics") or {}

        cics_commands = cics.get("commands") or []
        link_programs = cics.get("link_programs") or []

        if not cics_commands and not link_programs:
            continue

        for cmd in cics_commands:
            if not isinstance(cmd, dict):
                continue
            raw = cmd.get("original_sql") or cmd.get("sql_text") or ""
            extracted = _extract_from_sql(raw)
            for t in extracted.get("transactions", []):
                if t not in seen_t:
                    seen_t.add(t)
                    transactions.append({"name": t, "program": program_name, "inferred": True})
            for p in extracted.get("programs", []):
                if p not in seen_p:
                    seen_p.add(p)
                    programs.append({"name": p, "inferred": True})
            for f in extracted.get("files", []):
                if f not in seen_f:
                    seen_f.add(f)
                    files.append({"name": f, "inferred": True})
            for m in extracted.get("maps", []) + extracted.get("mapsets", []):
                if m not in seen_m:
                    seen_m.add(m)
                    mapsets.append(m)

        for p in link_programs:
            p = (p or "").strip().upper()
            if p and p not in seen_p:
                seen_p.add(p)
                programs.append({"name": p, "inferred": True})

    result: Dict[str, Any] = {
        "transactions": transactions,
        "programs": programs,
        "files": files,
        "mapsets": mapsets,
        "db2_entries": [],
        "source": "inferred",
    }
    return result


def extract_and_merge_cics(
    ir_files: Dict[str, Path],
    output_path: Path,
    merge_with_existing: bool = True,
) -> Dict[str, Any]:
    """
    Extract CICS resources from IR and write to output_path.
    When merge_with_existing and file exists, merges inferred with existing.

    Returns { "success": bool, "path": str, "data": dict, "error": optional str }
    """
    if not ir_files:
        return {"success": False, "path": str(output_path), "data": {}, "error": "No IR files"}

    inferred = extract_cics_resources_from_ir(ir_files)
    has_any = (
        inferred.get("transactions")
        or inferred.get("programs")
        or inferred.get("files")
        or inferred.get("mapsets")
    )
    if not has_any:
        logger.info("CICS IR extractor: no resources found")
        data = inferred
    else:
        if merge_with_existing and output_path.exists():
            try:
                existing = json.loads(output_path.read_text(encoding="utf-8"))
                for key in ("transactions", "programs", "files", "mapsets"):
                    existing_list = existing.get(key) or []
                    inferred_list = inferred.get(key) or []
                    seen = {_norm(e) for e in existing_list}
                    for item in inferred_list:
                        n = _norm(item)
                        if n not in seen:
                            seen.add(n)
                            existing_list.append(item)
                    existing[key] = existing_list
                data = existing
            except Exception as e:
                logger.warning(f"Could not merge existing CICS resources: {e}")
                data = inferred
        else:
            data = inferred

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        logger.info(f"CICS IR extractor: wrote {len(data.get('transactions', []))} transaction(s)")
        return {"success": True, "path": str(output_path), "data": data}
    except Exception as e:
        logger.error(f"Failed to write cics_resources.json: {e}", exc_info=True)
        return {"success": False, "path": str(output_path), "data": data, "error": str(e)}


def _norm(item: Any) -> str:
    """Normalize item for dedup (name or dict with 'name')."""
    if isinstance(item, dict):
        return (item.get("name") or "").upper()
    return str(item).upper()
