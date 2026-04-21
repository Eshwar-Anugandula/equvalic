"""
Batch Schedule Extractor

Derives batch job flow (program execution order) from:
- User-provided batch_schedule.json (or CSV) in the repo
- PRCSEQ-style copybooks (VALUE 'PROGNAME' sequences)
- JCL metadata (EXECUTE PGM=, RUN PROGRAM from TSO SYSIN)
"""
from pathlib import Path
import json
import re
from typing import Dict, Any, List, Optional
from utils.system_logging import SystemLogger

logger = SystemLogger("services.batch_schedule_extractor")

# Locations to look for user-provided schedule (relative to source_dir)
USER_SCHEDULE_CANDIDATES = (
    "batch_schedule.json",
    "config/batch_schedule.json",
    "scheduler/batch_schedule.json",
)
# Regex: COBOL VALUE 'programname' (6-8 alphanumeric, typical mainframe program id)
PRCSEQ_VALUE_PATTERN = re.compile(r"VALUE\s+['\"]([A-Z0-9]{4,8})['\"]", re.IGNORECASE)


def extract_from_user_file(source_dir: Path) -> Optional[Dict[str, Any]]:
    """
    Load user-provided batch_schedule.json if present.
    Expected shape: { "sequence": ["PROG1", "PROG2", ...], optional "steps": [...] }
    """
    for rel in USER_SCHEDULE_CANDIDATES:
        path = source_dir / rel
        if not path.exists():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
            data = json.loads(text)
            seq = data.get("sequence")
            if isinstance(seq, list) and len(seq) > 0:
                return {
                    "sequence": [str(s).strip() for s in seq],
                    "source": "user",
                    "source_file": rel,
                    "steps": data.get("steps", []),
                }
        except Exception as e:
            logger.warning(f"Could not load user schedule from {path}: {e}")
    return None


# Prefer copybooks that look like process-sequence definitions
PRCSEQ_STEM_PATTERN = re.compile(r"PRCSEQ|BCHCON|BATCH|SEQUENCE", re.IGNORECASE)
# Program names: 6-8 alphanumeric; exclude literal patterns like YYYYYNN (2 or fewer distinct chars)
def _looks_like_program_id(name: str) -> bool:
    if len(name) < 4 or len(name) > 8:
        return False
    if not name.isalnum() or not name.isupper():
        return False
    if len(set(name)) <= 2:
        return False
    return True


def extract_from_copybooks(copybook_paths: List[Path]) -> Optional[Dict[str, Any]]:
    """
    Scan copybooks for PRCSEQ-style VALUE 'PROGNAME' sequences.
    Prefer copybooks named PRCSEQ/BCHCON; then any with a sequence of program-like ids.
    Returns first non-empty sequence found (order preserved).
    """
    def scan(cpath: Path) -> Optional[Dict[str, Any]]:
        try:
            text = cpath.read_text(encoding="utf-8", errors="ignore")
            seen: set = set()
            sequence: List[str] = []
            for m in PRCSEQ_VALUE_PATTERN.finditer(text):
                name = m.group(1).strip().upper()
                if _looks_like_program_id(name) and name not in seen:
                    seen.add(name)
                    sequence.append(name)
            if sequence:
                return {
                    "sequence": sequence,
                    "source": "PRCSEQ",
                    "source_file": cpath.name,
                    "steps": [],
                }
        except Exception as e:
            logger.warning(f"Could not scan copybook {cpath}: {e}")
        return None

    # First pass: prefer PRCSEQ/BCHCON-named copybooks
    for cpath in copybook_paths:
        if PRCSEQ_STEM_PATTERN.search(cpath.stem):
            r = scan(cpath)
            if r:
                return r
    # Second pass: any copybook with a sequence
    for cpath in copybook_paths:
        r = scan(cpath)
        if r:
            return r
    return None


# System/TSO programs to exclude from batch sequence
JCL_EXCLUDE_PROGRAMS = frozenset(
    {"IKJEFT01", "IKJEFT1A", "IEFBR14", "IEBGENER", "IDCAMS", "SORT", "ICETOOL"}
)


def extract_from_dependency_graph(output_dir: Path) -> Optional[Dict[str, Any]]:
    """
    RCA #6: Infer batch schedule from DATA_FLOW_VIA_FILE / SHARES_FILE when no JCL.
    If Program A writes file F and Program B reads F, add A before B in sequence.
    """
    possible_paths = [
        output_dir / "project_dependency_graph.json",
        output_dir / "analysis" / "project_dependency_graph.json",
        output_dir / "analysis" / "analysis" / "project_dependency_graph.json",
    ]
    graph_path = None
    for p in possible_paths:
        if p.exists():
            graph_path = p
            break
    if not graph_path:
        return None
    try:
        data = json.loads(graph_path.read_text(encoding="utf-8", errors="ignore"))
    except Exception as e:
        logger.warning(f"Could not load project_dependency_graph: {e}")
        return None

    edges = data.get("edges") or []
    # Build producer->consumer dependencies
    deps: Dict[str, set] = {}  # prog -> set of progs that must run first
    all_progs: set = set()
    for e in edges:
        t = (e.get("type") or "").upper()
        fname = e.get("file")
        if not fname or t not in ("DATA_FLOW_VIA_FILE", "SHARES_FILE"):
            continue
        if t == "DATA_FLOW_VIA_FILE":
            producer, consumer = e.get("from"), e.get("to")
            if producer and consumer and producer != consumer:
                all_progs.add(producer)
                all_progs.add(consumer)
                deps.setdefault(consumer, set()).add(producer)
        elif t == "SHARES_FILE":
            progs = {e.get("from"), e.get("to")} - {None, ""}
            analysis_dir = output_dir / "analysis" / "analysis"
            if analysis_dir.exists() and len(progs) == 2:
                writers, readers = set(), set()
                for prog in progs:
                    for stem in (prog, prog.replace("-", "_"), prog.replace("_", "-")):
                        ir_path = analysis_dir / f"batch_{stem}" / "ir" / "IR.json"
                        if ir_path.exists():
                            try:
                                ir = json.loads(ir_path.read_text(encoding="utf-8", errors="ignore"))
                                for f in ir.get("io", {}).get("files", []) or []:
                                    name = (f.get("name") or f.get("ddname") or "").upper()
                                    fn = (fname or "").upper().replace("-", "_")
                                    if name and (name == fn or name.replace("-", "_") == fn):
                                        role = (f.get("role") or "").upper()
                                        if role == "OUTPUT":
                                            writers.add(prog)
                                        elif role in ("INPUT", "I-O"):
                                            readers.add(prog)
                            except Exception:
                                pass
                            break
                for w in writers:
                    for r in readers:
                        if w != r:
                            all_progs.add(w)
                            all_progs.add(r)
                            deps.setdefault(r, set()).add(w)

    if not deps:
        return None

    # Topological sort (producers before consumers)
    order: List[str] = []
    remaining = {p for p in all_progs if _looks_like_program_id(p)}
    while remaining:
        ready = [p for p in remaining if not (deps.get(p, set()) & remaining)]
        if not ready:
            break
        for p in sorted(ready):
            order.append(p)
            remaining.discard(p)

    if not order:
        return None
    return {
        "sequence": order,
        "source": "inferred_from_file_flow",
        "source_file": str(graph_path),
        "steps": [{"program": p, "order": i + 1} for i, p in enumerate(order)],
    }


def extract_from_jcl_metadata(output_dir: Path) -> Optional[Dict[str, Any]]:
    """
    Extract program sequence from JCL metadata files (batch_*/jcl_metadata.json).
    Uses programs_called with step order; excludes system programs (IKJEFT01, etc.).
    Returns first non-empty sequence found.
    """
    analysis_dir = output_dir / "analysis" / "analysis"
    if not analysis_dir.exists():
        return None

    for batch_dir in sorted(analysis_dir.iterdir()):
        if not batch_dir.is_dir() or not batch_dir.name.startswith("batch_"):
            continue
        jcl_path = batch_dir / "jcl_metadata.json"
        if not jcl_path.exists():
            continue
        try:
            data = json.loads(jcl_path.read_text(encoding="utf-8", errors="ignore"))
        except Exception as e:
            logger.warning(f"Could not read JCL metadata {jcl_path}: {e}")
            continue

        programs_called = data.get("programs_called") or []
        if not isinstance(programs_called, list):
            continue

        sequence: List[str] = []
        seen: set = set()
        for item in sorted(programs_called, key=lambda x: x.get("order", 999)):
            prog = (item.get("program") or "").strip().upper()
            if not prog or prog in JCL_EXCLUDE_PROGRAMS or prog in seen:
                continue
            if _looks_like_program_id(prog):
                seen.add(prog)
                sequence.append(prog)

        if sequence:
            return {
                "sequence": sequence,
                "source": "jcl",
                "source_file": data.get("file_name", jcl_path.name),
                "steps": [{"program": p, "order": i + 1} for i, p in enumerate(sequence)],
            }
    return None


def extract_batch_schedule(
    source_dir: Path,
    copybook_paths: List[Path],
    output_dir: Path,
) -> Dict[str, Any]:
    """
    Extract batch schedule from user file or copybooks and write batch_schedule.json.

    Args:
        source_dir: Repository root (for user batch_schedule.json).
        copybook_paths: List of copybook paths (for PRCSEQ scan).
        output_dir: Project output dir (analysis/unified will be under this or a sibling).

    Returns:
        { "success": bool, "path": str, "schedule": dict, "error": optional str }
    """
    # Prefer analysis/unified under output_dir (same as other unified artifacts)
    unified_dir = output_dir / "analysis" / "unified"
    unified_dir.mkdir(parents=True, exist_ok=True)
    out_path = unified_dir / "batch_schedule.json"

    schedule: Optional[Dict[str, Any]] = None

    # 1. User-provided file
    schedule = extract_from_user_file(source_dir)
    if schedule:
        logger.info(f"Batch schedule from user file: {schedule.get('source_file')}")

    # 2. PRCSEQ-style copybook scan
    if not schedule and copybook_paths:
        schedule = extract_from_copybooks(copybook_paths)
        if schedule:
            logger.info(f"Batch schedule from copybook: {schedule.get('source_file')}")

    # 3. JCL metadata (EXECUTE PGM=, RUN PROGRAM from TSO)
    if not schedule:
        schedule = extract_from_jcl_metadata(output_dir)
        if schedule:
            logger.info(f"Batch schedule from JCL: {schedule.get('source_file')}")

    # 4. RCA #6: Infer from SHARES_FILE / DATA_FLOW_VIA_FILE (producer before consumer)
    if not schedule:
        schedule = extract_from_dependency_graph(output_dir)
        if schedule:
            logger.info(f"Batch schedule inferred from file flow: {schedule.get('source_file')}")

    if not schedule:
        schedule = {
            "sequence": [],
            "source": "none",
            "source_file": None,
            "steps": [],
        }
        logger.info("No batch schedule found; writing empty schedule.")

    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(schedule, f, indent=2)
        return {
            "success": True,
            "path": str(out_path),
            "schedule": schedule,
        }
    except Exception as e:
        logger.error(f"Failed to write batch_schedule.json: {e}", exc_info=True)
        return {
            "success": False,
            "path": str(out_path),
            "schedule": schedule,
            "error": str(e),
        }
