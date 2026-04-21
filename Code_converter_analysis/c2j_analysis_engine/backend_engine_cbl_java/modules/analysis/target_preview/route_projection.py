import re
from typing import Any, Dict, List, Optional, Tuple

from .evidence import ref


def to_pascal_case(value: str) -> str:
    """
    Deterministic best-effort conversion for identifiers used in preview types.
    We intentionally keep this simple and stable (no external dependencies).
    """
    if value is None:
        return ""
    s = str(value).strip()
    if not s:
        return ""
    tokens = re.split(r"[^a-zA-Z0-9]+", s)
    tokens = [t for t in tokens if t]
    return "".join(t[:1].upper() + t[1:].lower() for t in tokens)


def to_kebab_case(value: str) -> str:
    if value is None:
        return ""
    s = str(value).strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-{2,}", "-", s)
    return s.strip("-")


def controller_name_for_online(program_name: str) -> str:
    return f"{to_pascal_case(program_name)}Controller"


def context_type_for_program(program_name: str) -> str:
    return f"{to_pascal_case(program_name)}ProgramContext"


def resolve_bms_info_for_program(
    program_name: str, bms_maps_flat: Dict[str, Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """
    Mirror the generator's general BMS resolution heuristics:
    - Prefer explicit "programs" mapping in bms_maps_flat entries
    - Else fall back to a direct map_key match
    - Else try map_key/program substring heuristics
    - Else try match by mapset_name
    """
    if not program_name:
        return None
    pu = str(program_name).upper().strip()
    if not pu:
        return None

    for _, info in (bms_maps_flat or {}).items():
        programs = info.get("programs") or set()
        if pu in programs:
            return info

    # Direct lookup by map name key
    if pu in (bms_maps_flat or {}):
        return bms_maps_flat[pu]

    # Substring heuristics (best effort)
    for map_key, info in (bms_maps_flat or {}).items():
        if map_key in pu or pu in map_key:
            return info

    # Mapset match
    mapset_upper = {str(info.get("mapset_name") or "").upper() for info in (bms_maps_flat or {}).values()}
    if pu in mapset_upper:
        for _, info in (bms_maps_flat or {}).items():
            if str(info.get("mapset_name") or "").upper().strip() == pu:
                return info

    return None


def project_online_and_batch_programs(
    classification_report: Dict[str, Any],
) -> Tuple[List[str], List[str]]:
    """
    Returns (online_programs, batch_programs).
    Generator logic treats CICS/Online programs as HTTP endpoints.
    """
    programs_by_env = (classification_report or {}).get("programs_by_environment") or {}
    batch = list(programs_by_env.get("Batch") or [])

    # In this repo, "CICS" is treated as online for endpoint generation.
    cics = list(programs_by_env.get("CICS") or [])
    online = list(programs_by_env.get("Online") or [])

    # Deduplicate while preserving stable order.
    seen = set()
    online_programs: List[str] = []
    for p in (cics + online):
        if p not in seen:
            seen.add(p)
            online_programs.append(p)

    return online_programs, batch


def compute_cics_transaction_endpoints(
    cics_resources: Dict[str, Any],
    valid_programs: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """
    Preview of CICS transaction gateway endpoints as they appear in generator templates:
      POST /api/cics/{transaction_id}
    """
    txns = (cics_resources or {}).get("transactions") or []
    endpoints: List[Dict[str, Any]] = []
    for t in txns:
        name = t.get("name") or t.get("transaction_id") or ""
        program = t.get("program") or ""
        if not name:
            continue
        if valid_programs is not None and program and program not in valid_programs:
            continue

        endpoints.append(
            {
                "id": f"CICS_GATEWAY_{str(name).upper()}",
                "category": "CICS",
                "enabled": True,
                "confidence": "high",
                "evidence": [
                    ref(
                        "cics_resources.json",
                        "transactions",
                        selector={"transaction": name, "program": program},
                        note="CICS gateway route matches conversion engine template cics_transaction_controller.java.j2",
                    ),
                    ref(
                        "classification_report.json",
                        "programs_by_environment",
                        selector={"program": program},
                        note="Program should be classified under CICS for gateway typing",
                    ),
                ],
                "http": {"method": "POST", "path": f"/api/cics/{to_kebab_case(name)}"},
                "controller": "CicsTransactionController",
                "legacyLink": {"type": "CICS_TRANSACTION", "transaction": name, "program": program},
                "requestType": context_type_for_program(program),
                "responseType": context_type_for_program(program),
            }
        )
    return endpoints


def compute_online_program_endpoints(
    online_programs: List[str],
    bms_maps_flat: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Preview of online REST endpoints as appear in generator templates:
      POST /api/{program-kebab}/execute
      POST /api/{program-kebab}/health
    """
    endpoints: List[Dict[str, Any]] = []
    for program in online_programs:
        if not program:
            continue

        bms_info = resolve_bms_info_for_program(program, bms_maps_flat)

        # If BMS info exists and has fields, generator uses the Map DTO for execute()
        if bms_info and (bms_info.get("fields") or []):
            dto_class = bms_info.get("dto_class") or ""
            request_type = dto_class
            response_type = dto_class
            typing_confidence = "high"
            typing_evidence = ref(
                "bms_maps.json",
                "mapsets[].maps[]",
                selector={"map_name": bms_info.get("map_name"), "dto_class": dto_class},
                note="BMS map fields present — execute() uses Map DTO per dto_generator",
            )
        else:
            request_type = context_type_for_program(program)
            response_type = context_type_for_program(program)
            typing_confidence = "medium"
            typing_evidence = ref(
                "bms_maps.json",
                "mapsets",
                selector={"program": program},
                note="No BMS map with fields resolved for program — fallback ProgramContext typing",
            )

        kebab = to_kebab_case(program)
        controller = controller_name_for_online(program)
        base_evidence = [
            ref(
                "classification_report.json",
                "programs_by_environment",
                selector={"program": program},
                note="Program listed under CICS and/or Online — routes follow rest_controller.java.j2",
            ),
        ]
        endpoints.append(
            {
                "id": f"ONLINE_EXECUTE_{str(program).upper()}",
                "category": "ONLINE",
                "enabled": True,
                "confidence": typing_confidence,
                "evidence": base_evidence + [typing_evidence],
                "http": {"method": "POST", "path": f"/api/{kebab}/execute"},
                "controller": controller,
                "legacyLink": {"type": "ONLINE_PROGRAM", "program": program},
                "requestType": request_type,
                "responseType": response_type,
            }
        )
        endpoints.append(
            {
                "id": f"ONLINE_HEALTH_{str(program).upper()}",
                "category": "ONLINE",
                "enabled": True,
                "confidence": "high",
                "evidence": base_evidence
                + [
                    ref(
                        "classification_report.json",
                        "programs_by_environment",
                        selector={"program": program},
                        note="Health endpoint is always POST /health in rest_controller template",
                    )
                ],
                "http": {"method": "POST", "path": f"/api/{kebab}/health"},
                "controller": controller,
                "legacyLink": {"type": "ONLINE_PROGRAM", "program": program},
                "requestType": None,
                "responseType": "String",
            }
        )
    return endpoints

