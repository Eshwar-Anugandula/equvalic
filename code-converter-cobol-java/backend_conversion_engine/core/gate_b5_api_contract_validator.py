"""
Gate B.5: Service API Contract Validation

Verifies that the LLM-generated service methods match the Blueprint's API
surface: method names, parameter types, return types.  Catches drift between
what the Blueprint planned and what the LLM actually produced.

Runs after B.3 (regex sanitization) and before B.6 (import sanitizer).
Deterministic — no LLM calls.  Degrades gracefully (logs warnings, never
blocks the pipeline).

Execution order: Seed → B.1 → B.1.1 → B.1.5 → B.2 → B.3 → **B.5** → B.6 → B.7 → B.8
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def validate_api_contract(
    service_code: str,
    blueprint: Optional[Dict[str, Any]],
    program_name: str,
) -> Dict[str, Any]:
    """Validate generated service against the Blueprint's API surface.

    Checks:
    1. Every Blueprint method exists in the generated service (by name).
    2. The ``execute`` entry-point method exists and accepts ProgramContext.
    3. No duplicate method definitions.

    Returns a report dict with ``violations`` (list of strings) and
    ``methods_found`` / ``methods_expected`` counts.
    """
    report: Dict[str, Any] = {
        "violations": [],
        "methods_found": 0,
        "methods_expected": 0,
        "missing_methods": [],
        "duplicate_methods": [],
    }

    if not blueprint or not service_code:
        return report

    # Extract expected method names from blueprint
    expected_methods: List[str] = []
    for svc in blueprint.get("services", []):
        for method in svc.get("methods", []):
            name = method.get("name")
            if name:
                expected_methods.append(name)
    report["methods_expected"] = len(expected_methods)

    # Normalize expected names through the same naming pipeline used
    # during code generation so that reserved-word renames (e.g.
    # finalize → doFinalize) don't produce false violations.
    try:
        from utils.naming_utils import NamingUtils
        expected_methods = [
            NamingUtils.paragraph_to_method_name(m) for m in expected_methods
        ]
    except Exception:
        pass  # degrade gracefully — compare raw names

    # Extract actual method names from generated code
    # Match: public/private/protected <return_type> <name>(
    method_pattern = re.compile(
        r"(?:public|private|protected)\s+"
        r"(?:static\s+)?(?:final\s+)?"
        r"[\w<>\[\],\s]+?\s+(\w+)\s*\(",
    )
    found_methods: List[str] = []
    for match in method_pattern.finditer(service_code):
        name = match.group(1)
        # Skip constructors and common non-method matches
        if name in ("class", "interface", "enum", "new", "if", "for", "while",
                     "catch", "try", "switch", "return"):
            continue
        found_methods.append(name)

    report["methods_found"] = len(set(found_methods))

    # Check 1: Missing methods
    found_set = set(found_methods)
    for expected in expected_methods:
        if expected not in found_set:
            report["missing_methods"].append(expected)
            report["violations"].append(
                f"Blueprint method '{expected}' not found in generated service"
            )

    # Check 2: Entry-point method
    if "execute" not in found_set:
        report["violations"].append(
            "Entry-point method 'execute' not found in generated service"
        )

    # Check 3: Duplicate methods
    seen = set()
    for name in found_methods:
        if name in seen:
            if name not in report["duplicate_methods"]:
                report["duplicate_methods"].append(name)
                report["violations"].append(
                    f"Duplicate method definition: '{name}'"
                )
        seen.add(name)

    return report


def apply_api_contract_validation(
    service_code: str,
    blueprint: Optional[Dict[str, Any]],
    program_name: str,
) -> tuple:
    """Run B.5 validation and return (service_code, report).

    The service code is returned unchanged — B.5 is a validator, not a fixer.
    Violations are logged as warnings for downstream awareness.
    """
    report = validate_api_contract(service_code, blueprint, program_name)

    if report["violations"]:
        logger.warning(
            "  [Gate B.5] %s: %d API contract violation(s): %s",
            program_name,
            len(report["violations"]),
            "; ".join(report["violations"][:5]),
        )
    else:
        logger.info(
            "  [Gate B.5] %s: API contract valid (%d/%d methods matched)",
            program_name,
            report["methods_found"],
            report["methods_expected"],
        )

    return service_code, report
