"""
Central COBOL-to-Java Naming Utilities

Phase 3 (Issue 4): Single source of truth for naming conversions across
cross_file_dependency_resolver, blueprint_generator, field_enrichment_service,
blueprint_merger, and other consumers.

Convention: Simple join (e.g. MATH-REQUEST -> MathRequest).
- Class names: PascalCase (capitalize each hyphen/underscore-separated part).
- Field names: camelCase (first part lowercase, rest capitalized).
"""
import re

# Java reserved words that may need escaping when used as identifiers
_JAVA_RESERVED = frozenset({
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char",
    "class", "const", "continue", "default", "do", "double", "else", "enum",
    "extends", "final", "finally", "float", "for", "goto", "if", "implements",
    "import", "instanceof", "int", "interface", "long", "native", "new",
    "package", "private", "protected", "public", "return", "short", "static",
    "strictfp", "super", "switch", "synchronized", "this", "throw", "throws",
    "transient", "try", "void", "volatile", "while", "true", "false", "null",
})


def cobol_to_java_class_name(cobol_name: str) -> str:
    """
    Convert COBOL name to Java class name (PascalCase).

    Examples:
        MATH-REQUEST -> MathRequest
        CUSTOMER-RECORD -> CustomerRecord
        ACCOUNT-RECORD -> AccountRecord
        ORDSTRUC -> Ordstruc

    Args:
        cobol_name: COBOL name (hyphenated or underscored)

    Returns:
        Java PascalCase class name
    """
    if not cobol_name or not str(cobol_name).strip():
        return ""
    s = str(cobol_name).strip()
    parts = re.split(r"[-_\s]+", s)
    parts = [p for p in parts if p]
    if not parts:
        return ""
    return "".join(part.capitalize() for part in parts)


def cobol_to_java_field_name(cobol_name: str) -> str:
    """
    Convert COBOL name to Java field name (camelCase).

    Examples:
        STATUS-CODE -> statusCode
        WS-CUSTOMER-NAME -> wsCustomerName
        ACCT-NUMBER -> acctNumber

    Args:
        cobol_name: COBOL field name

    Returns:
        Java camelCase field name
    """
    if not cobol_name or not str(cobol_name).strip():
        return ""
    s = str(cobol_name).strip()
    parts = re.split(r"[-_\s]+", s)
    parts = [p for p in parts if p]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0].lower()
    return parts[0].lower() + "".join(p.capitalize() for p in parts[1:])


def cobol_to_java_field_name_safe(cobol_name: str) -> str:
    """
    Like cobol_to_java_field_name but appends underscore if result is a Java reserved word.
    """
    name = cobol_to_java_field_name(cobol_name)
    if name and name.lower() in _JAVA_RESERVED:
        return name + "_"
    return name


def cobol_to_java_class_name_safe(cobol_name: str) -> str:
    """
    Like cobol_to_java_class_name but appends underscore if result is a Java reserved word.
    """
    name = cobol_to_java_class_name(cobol_name)
    if name and name.lower() in _JAVA_RESERVED:
        return name + "_"
    return name
