"""
BMS to COBOL Copybook Generator

Converts parsed BMS map definitions into in-memory COBOL copybook content.
Used when COPY mapset-name is used but .cpy is absent - resolve from .bms instead.

RCA 2.1 / 2.3: Enables preprocessor to expand COPY ACCTMAP when ACCTMAP.bms exists.
"""
from pathlib import Path
from typing import Optional
from utils.system_logging import SystemLogger

from .bms_parser import parse_bms_file

logger = SystemLogger("services.bms_to_copybook")


def bms_to_copybook_content(bms_path: Path) -> Optional[str]:
    """
    Parse a BMS file and generate COBOL copybook content.

    Produces structure:
      01 mapname.
         05 fieldname PIC X(n).
         ...

    Args:
        bms_path: Path to .bms file

    Returns:
        COBOL copybook content string, or None if parse fails
    """
    if not bms_path or not Path(bms_path).exists():
        return None
    try:
        data = parse_bms_file(Path(bms_path))
    except Exception as e:
        logger.warning(f"BMS parse failed for {bms_path}: {e}")
        return None

    maps = data.get("maps", [])
    if not maps:
        logger.warning(f"No maps found in BMS {bms_path}")
        return None

    lines = []
    lines.append(f"      *> BMS-generated copybook from {bms_path.name}")
    lines.append(f"      *> Mapset: {data.get('mapset', '')}")
    lines.append("")

    for map_entry in maps:
        map_name = map_entry.get("name", "MAP")
        fields = map_entry.get("fields", [])
        lines.append(f"       01 {map_name}.")
        for f in fields:
            if isinstance(f, dict):
                name = f.get("name", "FILLER")
                length = f.get("length", 1)
            else:
                name = str(f)
                length = 1
            lines.append(f"          05 {name} PIC X({length}).")
        lines.append("")

    content = "\n".join(lines).rstrip()
    logger.info(f"Generated COBOL copybook from BMS: {len(maps)} maps, {sum(len(m.get('fields',[])) for m in maps)} fields")
    return content
