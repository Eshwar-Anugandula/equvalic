"""RCA Gap 6: BMS parser test - verify ERRMSGO and all DFHMDF fields are captured."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from services.bms_parser import parse_bms_file


def test_bms_parser_includes_errmsgo():
    """ACCTMAP.bms has ERRMSGO field - must be in parsed output."""
    bms_path = Path(__file__).parent.parent / "output" / "test4" / "sources" / "test4" / "ACCTMAP.bms"
    if not bms_path.exists():
        bms_path = Path(__file__).parent.parent.parent.parent / "samples_for_testing" / "Test-repos-navneeth" / "test4" / "ACCTMAP.bms"
    if not bms_path.exists():
        return  # Skip if BMS file not available
    
    data = parse_bms_file(bms_path)
    maps = data.get("maps", [])
    acctscr = next((m for m in maps if m.get("name") == "ACCTSCR"), None)
    assert acctscr, "ACCTSCR map should exist"
    fields = acctscr.get("fields", [])
    field_names = [f["name"] if isinstance(f, dict) else f for f in fields]
    assert "ERRMSGO" in field_names, f"ERRMSGO must be in ACCTSCR fields; got {field_names}"


def test_bms_parser_all_named_fields():
    """All named DFHMDF fields (ACCTNOI, ACCTNAMEO, etc.) should be present."""
    bms_path = Path(__file__).parent.parent / "output" / "test4" / "sources" / "test4" / "ACCTMAP.bms"
    if not bms_path.exists():
        bms_path = Path(__file__).parent.parent.parent.parent / "samples_for_testing" / "Test-repos-navneeth" / "test4" / "ACCTMAP.bms"
    if not bms_path.exists():
        return
    
    data = parse_bms_file(bms_path)
    acctscr = next((m for m in data.get("maps", []) if m.get("name") == "ACCTSCR"), None)
    assert acctscr
    fields = acctscr.get("fields", [])
    field_names = [f["name"] if isinstance(f, dict) else f for f in fields]
    expected = ["ACCTNOI", "ACCTNAMEO", "ACCTTYPEO", "BALANCEO", "STATUSO", "ERRMSGO"]
    for name in expected:
        assert name in field_names, f"Field {name} should be in parsed fields; got {field_names}"
