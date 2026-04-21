"""
BMS Parser

Lightweight parser for BMS (Basic Mapping Support) files.
Extracts mapset name, map names, and field names (DFHMSD, DFHMDI, DFHMDF).
"""
from pathlib import Path
import json
import re
from typing import Dict, Any, List, Optional
from utils.system_logging import SystemLogger

logger = SystemLogger("services.bms_parser")

# DFHMSD mapset: name is the word before DFHMSD (e.g. "INQSET   DFHMSD")
RE_DFHMSD = re.compile(r"(\w+)\s+DFHMSD", re.IGNORECASE)
# Map: name DFHMDI (word before DFHMDI on same line)
RE_DFHMDI = re.compile(r"(\w+)\s+DFHMDI", re.IGNORECASE)
# Field: name DFHMDF (word before DFHMDF on same line)
RE_DFHMDF = re.compile(r"(\w+)\s+DFHMDF", re.IGNORECASE)
# LENGTH=n or LENGTH=(n) for PIC clause
RE_LENGTH = re.compile(r"LENGTH\s*=\s*(?:\((\d+)\)|(\d+))", re.IGNORECASE)


def _join_continuations(text: str) -> str:
    """Join BMS continuation lines (line ending with * or column 72 continuation)."""
    lines = text.splitlines()
    joined: List[str] = []
    current: List[str] = []
    for line in lines:
        # Continuation: line ends with * or has continuation in column 72
        stripped = line.rstrip()
        if not stripped:
            if current:
                joined.append(" ".join(current))
                current = []
            continue
        if len(stripped) > 72 and stripped[71] not in " *":
            # Possible continuation character in col 72
            rest = stripped[72:].strip()
            stripped = stripped[:72].rstrip()
            if stripped.endswith("*"):
                stripped = stripped[:-1].rstrip()
            current.append(stripped)
            if rest:
                current.append(rest)
            continue
        if stripped.endswith("*"):
            current.append(stripped[:-1].strip())
            continue
        # BMS continuation: X in column 72 or trailing ", X" / "  X"
        if (len(stripped) >= 72 and stripped[71:].rstrip() == "X") or (
            len(stripped) >= 2 and stripped[-1].upper() == "X" and stripped[-2] in " ,"
        ):
            current.append(stripped[:72].rstrip().rstrip("X").rstrip(",").rstrip() if len(stripped) >= 72 else stripped[:-1].rstrip())
            continue
        if current:
            current.append(stripped)
            joined.append(" ".join(current))
            current = []
        else:
            joined.append(stripped)
    if current:
        joined.append(" ".join(current))
    return "\n".join(joined)


def parse_bms_file(bms_path: Path) -> Dict[str, Any]:
    """
    Parse a single BMS file. Returns:
    { "mapset": str, "source_file": str, "maps": [ { "name": str, "fields": [str] }, ... ] }
    """
    try:
        text = bms_path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        logger.warning(f"Could not read BMS file {bms_path}: {e}")
        return {"mapset": bms_path.stem, "source_file": bms_path.name, "maps": []}

    text = _join_continuations(text)
    mapset = bms_path.stem
    m = RE_DFHMSD.search(text)
    if m:
        mapset = m.group(1).upper()

    maps: List[Dict[str, Any]] = []
    current_map: Optional[Dict[str, Any]] = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Skip pure comment lines; keep lines that contain DFHMDI/DFHMSD/DFHMDF (RCA Gap 6: continuation
        # can join comment with field definition, e.g. "* ERROR..." + "ERRMSGO DFHMDF" -> don't skip)
        if line.startswith("*") and "DFHMDI" not in line and "DFHMSD" not in line and "DFHMDF" not in line:
            continue
        for mdi in RE_DFHMDI.finditer(line):
            if current_map is not None:
                maps.append(current_map)
            current_map = {"name": mdi.group(1), "fields": []}
        if current_map is None:
            continue
        for mdf in RE_DFHMDF.finditer(line):
            name = mdf.group(1)
            if name.upper() != "DFHMDF":
                length = 1
                lm = RE_LENGTH.search(line)
                if lm:
                    length = int(lm.group(1) or lm.group(2) or "1")
                current_map["fields"].append({"name": name, "length": length})
    if current_map is not None:
        maps.append(current_map)

    return {
        "mapset": mapset,
        "source_file": bms_path.name,
        "maps": maps,
    }


def parse_bms_files(bms_paths: List[Path], output_path: Path) -> Dict[str, Any]:
    """
    Parse all BMS files and write bms_maps.json.
    Returns { "success": bool, "path": str, "data": dict, "error": optional str }
    """
    mapsets: List[Dict[str, Any]] = []
    for p in bms_paths:
        try:
            data = parse_bms_file(p)
            if data.get("maps"):
                mapsets.append(data)
            else:
                mapsets.append(data)
        except Exception as e:
            logger.warning(f"BMS parse error for {p}: {e}")

    payload = {"mapsets": mapsets}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        return {"success": True, "path": str(output_path), "data": payload}
    except Exception as e:
        logger.error(f"Failed to write bms_maps.json: {e}", exc_info=True)
        return {"success": False, "path": str(output_path), "data": payload, "error": str(e)}


def parse_bms_files_enhanced(
    bms_paths: List[Path],
    output_path: Path,
    program_linkage: Optional[Dict[str, Any]] = None,
    ir_files: Optional[Dict[str, Path]] = None
) -> Dict[str, Any]:
    """
    Parse BMS files with enhanced field name resolution.
    
    This function resolves BMS field names to program commarea field names
    so the conversion engine can generate correct REST-to-service mappings.
    
    Args:
        bms_paths: List of BMS file paths
        output_path: Path to output bms_maps.json
        program_linkage: BMS-to-program linkage from bms_program_linker
        ir_files: Dictionary mapping program names to IR file paths
    
    Returns:
        Result dictionary with success status and enhanced BMS data
    """
    # First, parse BMS files normally
    mapsets: List[Dict[str, Any]] = []
    for p in bms_paths:
        try:
            data = parse_bms_file(p)
            if data.get("maps"):
                mapsets.append(data)
            else:
                mapsets.append(data)
        except Exception as e:
            logger.warning(f"BMS parse error for {p}: {e}")
    
    # If linkage and IR files provided, resolve field names
    if program_linkage and ir_files:
        try:
            from .bms_field_resolver import resolve_bms_fields
            
            logger.info("Resolving BMS field names to program commarea fields...")
            
            for mapset_data in mapsets:
                resolve_bms_fields(mapset_data, program_linkage, ir_files)
            
            logger.info("✓ BMS field resolution complete")
        
        except Exception as e:
            logger.error(f"BMS field resolution failed: {e}", exc_info=True)
            logger.warning("Falling back to raw BMS field names")
    
    payload = {"mapsets": mapsets}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        
        return {
            "success": True,
            "path": str(output_path),
            "data": payload,
            "field_resolution_enabled": bool(program_linkage and ir_files)
        }
    
    except Exception as e:
        logger.error(f"Failed to write bms_maps.json: {e}", exc_info=True)
        return {
            "success": False,
            "path": str(output_path),
            "data": payload,
            "error": str(e)
        }


