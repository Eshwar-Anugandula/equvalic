"""
Java-style naming helpers extracted from the legacy ``_method_library`` mixin.

Single implementation for camelCase / PascalCase used by Gate C fixers.
"""

from __future__ import annotations

import re


def to_camel_case(name: str) -> str:
    """Convert a COBOL-ish or snake-ish identifier to camelCase."""
    if not name:
        return ""
    parts = re.split(r"[-_\s]+", name)
    if not parts:
        return name.lower()
    return parts[0].lower() + "".join(word.capitalize() for word in parts[1:])


def to_pascal_case(name: str) -> str:
    """PascalCase for JavaBeans-style names (getters/setters)."""
    if not name:
        return name
    camel = to_camel_case(name)
    return camel[0].upper() + camel[1:] if camel else camel
