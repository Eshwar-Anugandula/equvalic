"""
Repair LLM-generated Java for COBOL CALL / inter-program references.

Root causes addressed:
  1) Near-miss spellings of callee types (e.g. BalanceqryProgramContext vs BalqueryProgramContext)
     when IR metadata.called_programs uses the correct name (e.g. BALQUERY).
  2) Copying caller WORKING-STORAGE setters (setWsInputAccount) onto the callee ProgramContext
     instead of callee LINKAGE fields (often setLsAccountNumber for numeric account keys).

Analysis engine IR is treated as authoritative for callee program ids; fixes belong here
(conversion), not in analysis, for these classes of errors.
"""

from __future__ import annotations

import difflib
import re
import logging
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


def _called_program_names(ir_data: Dict[str, Any]) -> List[str]:
    raw = (
        ir_data.get("metadata", {}).get("called_programs")
        or ir_data.get("called_programs")
        or []
    )
    out: List[str] = []
    for c in raw:
        if isinstance(c, str) and c.strip():
            out.append(c.strip())
    return out


def _owning_service_program_contexts(java: str) -> Set[str]:
    """ProgramContext types that belong to the service currently being sanitized.

    The callee sanitizer runs on a whole service file, not just a CALL snippet.
    If we globally rewrite every near-match to a known callee context, we can
    accidentally mutate the owning service's own ``FooProgramContext`` into the
    callee's ``BarProgramContext`` when the names are similar (for example
    ``DatedaysProgramContext`` -> ``DatecalcProgramContext``).
    """
    protected: Set[str] = set()
    for m in re.finditer(r"\bpublic\s+class\s+([A-Z][A-Za-z0-9]*)Service\b", java):
        protected.add(f"{m.group(1)}ProgramContext")
    return protected


def _fix_program_context_typos(
    java: str,
    expected: Set[str],
    protected: Optional[Set[str]] = None,
) -> str:
    if not expected:
        return java
    exp_list = sorted(expected)
    protected = set(protected or ())

    def repl(m: re.Match[str]) -> str:
        word = m.group(1)
        if word in expected or word in protected:
            return m.group(0)
        matches = difflib.get_close_matches(word, exp_list, n=1, cutoff=0.82)
        if matches:
            logger.debug(
                "[callee_sanitizer] ProgramContext typo: %s -> %s", word, matches[0]
            )
            return matches[0]
        return m.group(0)

    return re.sub(r"\b([A-Za-z]+ProgramContext)\b", repl, java)


def _fix_service_identifier_typos(java: str, expected_vars: Set[str], expected_types: Set[str]) -> str:
    """Fix camelCase *Service variables and PascalCase *Service type references."""

    def repl_var(m: re.Match[str]) -> str:
        word = m.group(1)
        if word in expected_vars:
            return word
        matches = difflib.get_close_matches(word, sorted(expected_vars), n=1, cutoff=0.80)
        if matches:
            logger.debug(
                "[callee_sanitizer] service variable typo: %s -> %s", word, matches[0]
            )
            return matches[0]
        return word

    def repl_type(m: re.Match[str]) -> str:
        word = m.group(1)
        if word in expected_types:
            return word
        matches = difflib.get_close_matches(word, sorted(expected_types), n=1, cutoff=0.80)
        if matches:
            logger.debug(
                "[callee_sanitizer] service class typo: %s -> %s", word, matches[0]
            )
            return matches[0]
        return word

    java = re.sub(r"\b([a-z][a-zA-Z0-9]*Service)\b", repl_var, java)
    java = re.sub(r"\b([A-Z][a-zA-Z0-9]*Service)\b", repl_type, java)
    return java


def _fix_callee_ctx_local_variable_typos(
    java: str, callee_pascals: Set[str], naming: Any
) -> str:
    """Fix local names like balanceqryCtx -> balqueryCtx (LLM letter transpositions)."""
    expected = {naming.to_camel_case(p) + "Ctx" for p in callee_pascals}
    if not expected:
        return java
    exp_list = sorted(expected)

    def repl(m: re.Match[str]) -> str:
        word = m.group(1)
        if word in expected:
            return word
        matches = difflib.get_close_matches(word, exp_list, n=1, cutoff=0.72)
        if matches:
            logger.debug(
                "[callee_sanitizer] callee ctx var typo: %s -> %s", word, matches[0]
            )
            return matches[0]
        return word

    return re.sub(r"\b([a-z][a-zA-Z0-9]*Ctx)\b", repl, java)


def _fix_callee_ctx_ws_input_to_ls_account(java: str, callee_pascals: Set[str]) -> str:
    """
    Rewrite mistaken setWsInputAccount on callee ProgramContext variables.

    For each local `SomePascalProgramContext var =`, if SomePascal is a known callee,
    map setWsInputAccount(arg) -> setLsAccountNumber(arg != null ? arg.longValue() : null)
    when arg is likely Integer (caller WS-INPUT-ACCOUNT pattern).
    """
    for pascal in sorted(callee_pascals, key=len, reverse=True):
        ctx_type = f"{pascal}ProgramContext"
        decl_re = re.compile(rf"\b{re.escape(ctx_type)}\s+(\w+)\s*=")
        vars_for_type = decl_re.findall(java)
        if not vars_for_type:
            continue
        for var in set(vars_for_type):
            java = re.sub(
                rf"{re.escape(var)}\.setWsInputAccount\(([^)]*)\)",
                rf"{var}.setLsAccountNumber(\1 != null ? \1.longValue() : null)",
                java,
            )
    return java


def sanitize_java_for_ir_callees(
    java: str,
    ir_data: Dict[str, Any],
    naming: Any,
) -> str:
    """
    Apply all callee-aware repairs to a Java fragment (e.g. one generated method).

    ``naming`` must provide ``to_pascal_case(str)`` and ``to_camel_case(str)`` like NamingUtils.
    """
    called = _called_program_names(ir_data)
    if not called:
        return _fix_resp_code_88_string_comparisons(java)

    callee_pascals: Set[str] = set()
    expected_ctx: Set[str] = set()
    expected_vars: Set[str] = set()
    expected_types: Set[str] = set()

    for raw in called:
        pascal = naming.to_pascal_case(raw)
        callee_pascals.add(pascal)
        expected_ctx.add(f"{pascal}ProgramContext")
        svc = f"{pascal}Service"
        expected_types.add(svc)
        expected_vars.add(naming.to_camel_case(svc))

    protected_ctx = _owning_service_program_contexts(java)

    java = _fix_program_context_typos(java, expected_ctx, protected_ctx)
    java = _fix_service_identifier_typos(java, expected_vars, expected_types)
    java = _fix_callee_ctx_local_variable_typos(java, callee_pascals, naming)
    java = _fix_callee_ctx_ws_input_to_ls_account(java, callee_pascals)
    java = _replace_missing_call_target_stub(java, ir_data, naming)
    java = _fix_resp_code_88_string_comparisons(java)
    return java


def _fix_resp_code_88_string_comparisons(java: str) -> str:
    """
    COBOL 88-level names (e.g. RESP-SUCCESS) are not stored in PIC 9(02) fields;
    Java should compare numeric display codes (\"00\", \"01\").
    """
    # Common LLM mistake: compare getRespCode() to 88 names as strings
    java = java.replace(
        '"RESP-SUCCESS".equals(ctx.getRespCode())',
        '("00".equals(ctx.getRespCode()) || "0".equals(ctx.getRespCode()))',
    )
    java = java.replace(
        '"RESP-NOT-FOUND".equals(ctx.getRespCode())',
        '"01".equals(ctx.getRespCode())',
    )
    return java


def _is_call_stub_exception_message(message: str) -> bool:
    """True if IllegalStateException text indicates LLM refused to emit CALL delegation."""
    if not message:
        return False
    u = message.upper()
    needles = (
        "MISSING CALL",
        "MISSING INJECTED",
        "CALL-BALANCE-QUERY",
        "BALANCE-QUERY",
        "SERVICE/CONTEXT NOT PROVIDED",
        "NOT PROVIDED IN AVAILABLE",
        "WIRE BALQUERY",
        "MISSING CALLED SERVICE",
    )
    return any(n in u for n in needles)


def _delegation_snippet(
    ind: str,
    ind_in: str,
    callee_ctx: str,
    svc_var: str,
) -> str:
    """Shared try/delegate/catch block (java.lang only — no Spring DAO imports required)."""
    return (
        f"{ind}try {{\n"
        f"{ind_in}{callee_ctx} calleeCtx = new {callee_ctx}();\n"
        f"{ind_in}calleeCtx.setLsAccountNumber(ctx.getWsInputAccount() != null "
        f"? ctx.getWsInputAccount().longValue() : null);\n"
        f"{ind_in}{svc_var}.execute(calleeCtx);\n"
        f"{ind_in}ctx.setRespCode(calleeCtx.getLsRespCode());\n"
        f"{ind_in}ctx.setRespMessage(calleeCtx.getLsRespMessage());\n"
        f"{ind_in}ctx.setRespBalance(calleeCtx.getLsRespBalance());\n"
        f"{ind}}} catch (RuntimeException ex) {{\n"
        f'{ind_in}log.error("CALL delegation failed for wsInputAccount={{}}", '
        f"ctx.getWsInputAccount(), ex);\n"
        f'{ind_in}throw new IllegalStateException("CALL delegation failed", ex);\n'
        f"{ind}}}\n"
    )


def _replace_legacy_try_catch_call_stub(
    java: str,
    ir_data: Dict[str, Any],
    naming: Any,
) -> Optional[str]:
    """
    Legacy LLM shape: try { throw new IllegalStateException(\"Missing CALL target...\"); }
    catch (IllegalStateException ...) { ... }
    """
    marker = 'throw new IllegalStateException("Missing CALL target'
    if marker not in java:
        return None
    called = _called_program_names(ir_data)
    if not called:
        return None

    callee_raw = called[0].strip()
    pascal = naming.to_pascal_case(callee_raw)
    svc_var = naming.to_camel_case(f"{pascal}Service")
    callee_ctx = f"{pascal}ProgramContext"

    pos = java.find(marker)
    try_kw = java.rfind("try {", 0, pos)
    if try_kw == -1:
        return None

    catch_sub = "} catch (IllegalStateException"
    catch_start = java.find(catch_sub, pos)
    if catch_start == -1:
        return None

    catch_open = java.find("{", catch_start)
    if catch_open == -1:
        return None

    depth = 0
    i = catch_open
    end = len(java)
    while i < len(java):
        c = java[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
        i += 1
    else:
        return None

    line_start = java.rfind("\n", 0, try_kw) + 1
    indent_m = re.match(r"(\s*)", java[line_start:try_kw])
    ind = indent_m.group(1) if indent_m else "    "
    ind_in = ind + "    "

    replacement = _delegation_snippet(ind, ind_in, callee_ctx, svc_var)
    out = java[:try_kw] + replacement + java[end:]
    logger.info(
        "[callee_sanitizer] Replaced try/catch CALL stub with %s delegation", svc_var
    )
    return out


def _replace_flat_illegal_state_call_stub(
    java: str,
    ir_data: Dict[str, Any],
    naming: Any,
) -> str:
    """
    Newer LLM shape: no try — log.error + throw IllegalStateException(\"Missing injected service...\")
    or similar. Replaces from // CALL or log.error(CALL...) through the throw.
    """
    if "throw new IllegalStateException" not in java:
        return java
    called = _called_program_names(ir_data)
    if not called:
        return java

    throw_match: Optional[re.Match[str]] = None
    for m in re.finditer(
        r'throw new IllegalStateException\s*\(\s*"((?:[^"\\]|\\.)*)"\s*\)\s*;',
        java,
    ):
        if _is_call_stub_exception_message(m.group(1)):
            throw_match = m
            break
    if not throw_match:
        return java

    throw_start = throw_match.start()
    throw_end = throw_match.end()
    prefix = java[:throw_start]

    call_idx = prefix.rfind("// CALL")
    if call_idx != -1:
        block_start = prefix.rfind("\n", 0, call_idx) + 1
    else:
        log_idx = prefix.rfind("log.error")
        if log_idx != -1 and "CALL" in java[log_idx:throw_start]:
            block_start = prefix.rfind("\n", 0, log_idx) + 1
        else:
            block_start = throw_start

    callee_raw = called[0].strip()
    pascal = naming.to_pascal_case(callee_raw)
    svc_var = naming.to_camel_case(f"{pascal}Service")
    callee_ctx = f"{pascal}ProgramContext"

    line_start = java.rfind("\n", 0, block_start) + 1
    indent_m = re.match(r"(\s*)", java[line_start : block_start + 1])
    ind = indent_m.group(1) if indent_m else "    "
    ind_in = ind + "    "

    replacement = _delegation_snippet(ind, ind_in, callee_ctx, svc_var)
    logger.info(
        "[callee_sanitizer] Replaced flat IllegalStateException CALL stub with %s delegation",
        svc_var,
    )
    return java[:block_start] + replacement + java[throw_end:]


def _replace_missing_call_target_stub(
    java: str,
    ir_data: Dict[str, Any],
    naming: Any,
) -> str:
    """
    Replace LLM stubs that refuse CALL delegation with real ``*Service.execute`` wiring
    when IR lists callees.

    Handles (1) legacy try/catch throw shapes and (2) flat log + throw shapes.
    """
    legacy = _replace_legacy_try_catch_call_stub(java, ir_data, naming)
    if legacy is not None:
        return legacy
    return _replace_flat_illegal_state_call_stub(java, ir_data, naming)
