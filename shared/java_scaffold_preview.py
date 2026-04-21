"""
Java scaffolding dry-run: planned FQNs from manifest + generator naming rules.

Used for Target Preview (analysis) and conversion ``dry_run_scaffold`` without
emitting method bodies or running SQL analysis. Keep ``cobol_to_java_pascal_case``
in sync with ``backend_conversion_engine/utils/naming_utils.py`` (NamingUtils.to_pascal_case).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple


def cobol_to_java_pascal_case(cobol_name: str) -> str:
    """Mirror NamingUtils.to_pascal_case for stable FQN projection."""
    if not cobol_name:
        return ""
    if "-" not in cobol_name and "_" not in cobol_name:
        has_lower = any(c.islower() for c in cobol_name)
        has_upper = any(c.isupper() for c in cobol_name)
        if cobol_name and cobol_name[0].isupper() and has_lower and has_upper:
            return cobol_name
    clean = re.sub(r"^[0-9-]+", "", cobol_name)
    parts = re.split(r"[-_]", clean)
    result_parts: List[str] = []
    for word in parts:
        if word:
            is_all_upper = word.isupper()
            is_all_lower = word.islower()
            if is_all_upper or is_all_lower:
                result_parts.append(word.capitalize())
            else:
                result_parts.append(word[0].upper() + word[1:])
    return "".join(result_parts)


def _class_type_upper(raw: Any) -> str:
    return str(raw or "").strip().upper()


def _find_manifest_service(
    manifest: Dict[str, Any], program_name: str
) -> Optional[Dict[str, Any]]:
    target = program_name.strip().upper()
    for cls in manifest.get("classes") or []:
        if not isinstance(cls, dict):
            continue
        if _class_type_upper(cls.get("type")) != "SERVICE":
            continue
        mf = (cls.get("mapped_from") or "").strip().upper()
        if mf == target:
            return cls
    return None


def _default_service_package(group_id: str) -> str:
    return f"{group_id}.util.service"


def _dto_package(group_id: str) -> str:
    return f"{group_id}.shared.dto"


def _main_package(group_id: str) -> str:
    return f"{group_id}.main"


def _program_environment(
    program_upper: str, classification_report: Optional[Dict[str, Any]]
) -> str:
    if not classification_report:
        return "UNKNOWN"
    pbe = classification_report.get("programs_by_environment") or {}
    for env_key, names in pbe.items():
        env = str(env_key).upper()
        if env not in ("BATCH", "CICS", "ONLINE"):
            continue
        for n in names or []:
            if isinstance(n, dict):
                nm = (n.get("name") or n.get("program") or "").strip()
            else:
                nm = str(n).strip()
            if nm.upper() == program_upper:
                return "BATCH" if env == "BATCH" else "ONLINE"
    return "UNKNOWN"


def _cics_program_names(cics_resources: Optional[Dict[str, Any]]) -> set:
    out: set = set()
    if not cics_resources:
        return out
    for p in cics_resources.get("programs") or []:
        if isinstance(p, dict):
            n = p.get("name")
        else:
            n = p
        if n:
            out.add(str(n).strip().upper())
    for t in cics_resources.get("transactions") or []:
        if isinstance(t, dict) and t.get("program"):
            out.add(str(t["program"]).strip().upper())
    return out


def _jcl_sequence_programs(batch_schedule: Optional[Dict[str, Any]]) -> set:
    out: set = set()
    if not batch_schedule:
        return out
    for p in batch_schedule.get("sequence") or []:
        if isinstance(p, dict):
            n = p.get("name")
        else:
            n = p
        if n:
            out.add(str(n).strip().upper())
    return out


def build_java_scaffold_preview(
    manifest: Dict[str, Any],
    *,
    group_id: str,
    ir_program_names: List[str],
    classification_report: Optional[Dict[str, Any]] = None,
    cics_resources: Optional[Dict[str, Any]] = None,
    batch_schedule: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Plan Java compilation units the generator would typically create (structure only).

    Does not include SQL-derived entities, REDEFINES unions, or JCL plugin artifacts.
    """
    units: List[Dict[str, Any]] = []
    default_svc_pkg = _default_service_package(group_id)
    dto_pkg = _dto_package(group_id)
    main_pkg = _main_package(group_id)

    # 1) Manifest-declared classes (explicit FQNs)
    seen_fqns: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for cls in manifest.get("classes") or []:
        if not isinstance(cls, dict):
            continue
        name = cls.get("name")
        pkg = cls.get("package")
        if not name or not pkg:
            continue
        fqn = f"{pkg}.{name}"
        kind = _class_type_upper(cls.get("type")) or "CLASS"
        entry = {
            "fqn": fqn,
            "kind": kind,
            "source": "manifest.class",
            "program": (cls.get("mapped_from") or "").strip() or None,
        }
        units.append(entry)
        seen_fqns[fqn].append(entry)

    # 2) Main application (always)
    main_fqn = f"{main_pkg}.MainApplication"
    e = {
        "fqn": main_fqn,
        "kind": "MAIN_APPLICATION",
        "source": "generator.convention",
        "program": None,
    }
    units.append(e)
    seen_fqns[main_fqn].append(e)

    # 3) CICS gateway controller (singleton)
    cics_tx = cics_resources or {}
    has_cics = bool(
        (cics_tx.get("transactions") or [])
        or (cics_tx.get("programs") or [])
    )
    if has_cics:
        cfqn = f"{main_pkg}.CicsTransactionController"
        ce = {
            "fqn": cfqn,
            "kind": "CICS_GATEWAY",
            "source": "generator.convention",
            "program": None,
        }
        units.append(ce)
        seen_fqns[cfqn].append(ce)

    c_prog = _cics_program_names(cics_resources)
    jcl_seq = _jcl_sequence_programs(batch_schedule)

    # 4) Per IR program: ProgramContext, Service, optional Controller / Runner
    for program_name in ir_program_names:
        if not program_name:
            continue
        pu = program_name.strip().upper()
        pascal = cobol_to_java_pascal_case(program_name)

        # ProgramContext
        ctx_name = f"{pascal}ProgramContext"
        ctx_fqn = f"{dto_pkg}.{ctx_name}"
        ctx_entry = {
            "fqn": ctx_fqn,
            "kind": "PROGRAM_CONTEXT",
            "source": "generator.convention",
            "program": program_name,
        }
        units.append(ctx_entry)
        seen_fqns[ctx_fqn].append(ctx_entry)

        svc_def = _find_manifest_service(manifest, program_name)
        if svc_def is None:
            sname = f"{pascal}Service"
            spkg = default_svc_pkg
            svc_fqn = f"{spkg}.{sname}"
            se = {
                "fqn": svc_fqn,
                "kind": "SERVICE",
                "source": "generator.convention",
                "program": program_name,
            }
            units.append(se)
            seen_fqns[svc_fqn].append(se)
        # When manifest lists SERVICE, it was already added in step 1.

        env = _program_environment(pu, classification_report)
        if pu in c_prog:
            env = "ONLINE"
        if env == "ONLINE":
            ctrl_fqn = f"{main_pkg}.{pascal}Controller"
            ce2 = {
                "fqn": ctrl_fqn,
                "kind": "REST_CONTROLLER",
                "source": "generator.convention",
                "program": program_name,
            }
            units.append(ce2)
            seen_fqns[ctrl_fqn].append(ce2)
        elif env == "BATCH" and pu not in jcl_seq:
            run_fqn = f"{main_pkg}.{pascal}Runner"
            re = {
                "fqn": run_fqn,
                "kind": "BATCH_RUNNER",
                "source": "generator.convention",
                "program": program_name,
            }
            units.append(re)
            seen_fqns[run_fqn].append(re)

    collisions: List[Dict[str, Any]] = []
    for fqn, refs in seen_fqns.items():
        if len(refs) > 1:
            collisions.append(
                {
                    "fqn": fqn,
                    "count": len(refs),
                    "units": refs,
                }
            )

    by_kind: Dict[str, int] = defaultdict(int)
    for u in units:
        by_kind[str(u.get("kind") or "?")] += 1

    return {
        "meta": {
            "schema_version": "1.0",
            "description": "Planned Java scaffolding FQNs (no SQL-derived classes)",
        },
        "group_id": group_id,
        "units": units,
        "unit_count": len(units),
        "collision_count": len(collisions),
        "collisions": collisions,
        "stats": {"by_kind": dict(by_kind)},
    }


def build_java_scaffold_preview_json(preview: Dict[str, Any]) -> str:
    return json.dumps(preview, indent=2)
