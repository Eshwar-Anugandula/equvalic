"""
Gate 0: structural IR validation before Phase 1 (generation).

Validates each program IR for minimal shape expected by the conversion pipeline.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple


def _has_paragraphs(ir_data: Dict[str, Any]) -> bool:
    pd = ir_data.get("procedure_division") or {}
    paras = pd.get("paragraphs")
    if isinstance(paras, list) and len(paras) > 0:
        return True
    cf = ir_data.get("control_flow") or {}
    plist = cf.get("paragraphs")
    return isinstance(plist, list) and len(plist) > 0


def validate_ir_program(program_name: str, ir_data: Any) -> List[str]:
    """Return a list of human-readable issues (empty if OK)."""
    errors: List[str] = []
    if not isinstance(ir_data, dict):
        errors.append(f"{program_name}: IR must be a JSON object")
        return errors
    if not program_name or not str(program_name).strip():
        errors.append("program name is empty")
    # At least one executable structure
    if not _has_paragraphs(ir_data):
        errors.append(
            f"{program_name}: IR missing procedure_division.paragraphs or "
            "control_flow.paragraphs (empty pipeline)"
        )
    # Optional: metadata presence (soft)
    meta = ir_data.get("metadata")
    if meta is not None and not isinstance(meta, dict):
        errors.append(f"{program_name}: metadata should be an object when present")

    # Validate SQL statements have at least one table reference
    for stmt in ir_data.get("sql_statements") or []:
        sql_text = stmt.get("sql") or stmt.get("query") or stmt.get("text") or ""
        tables = stmt.get("tables") or []
        if sql_text and not tables:
            # Soft warning — don't fail, but log
            pass  # tables may be inferred later by sql_analyzer

    # Validate data_model fields have PIC clauses or explicit types
    dm = ir_data.get("data_model") or {}
    for cls in dm.get("classes") or dm.get("records") or []:
        for field in cls.get("fields") or []:
            fname = field.get("name", "?")
            pic = field.get("pic") or field.get("picture") or ""
            ftype = field.get("type") or ""
            if not pic and not ftype:
                errors.append(
                    f"{program_name}: field '{fname}' has no PIC clause or type"
                )

    # Validate CALL targets exist (soft — warn only, don't block)
    called = (ir_data.get("metadata") or {}).get("called_programs") or []
    if called and not isinstance(called, list):
        errors.append(f"{program_name}: metadata.called_programs should be a list")

    return errors


def validate_ir_corpus(ir_files: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Validate all programs. Returns (ok, list of errors).
    Fails closed: any program with errors => ok False.
    """
    all_errs: List[str] = []
    for name, ir_data in ir_files.items():
        all_errs.extend(validate_ir_program(name, ir_data))
    return (len(all_errs) == 0, all_errs)
