"""
Wave plan ↔ Conversion Engine contract fields (see architecture/conversion-engine-hld.md §5–6).
"""
from typing import Any, Dict


def wave_plan_program_contract(execution_env: str) -> Dict[str, Any]:
    """
    ``requires_ir`` — when True, conversion expects per-program COBOL IR artifacts
    under ``analysis/analysis/batch_<NAME>/`` (or online prefix).

    ``conversion_mode`` — ``cobol_ir`` | ``utility`` | ``jcl_dialect`` | ``copybook_inline``
    """
    env = (execution_env or "BATCH").upper()
    if env == "UTILITY":
        return {"requires_ir": False, "conversion_mode": "utility"}
    if env == "JCL":
        return {"requires_ir": False, "conversion_mode": "jcl_dialect"}
    if env in ("COPYBOOK", "COPY"):
        return {"requires_ir": False, "conversion_mode": "copybook_inline"}
    if env == "SQL_REFERENCE":
        return {"requires_ir": False, "conversion_mode": "sql_reference"}
    return {"requires_ir": True, "conversion_mode": "cobol_ir"}
