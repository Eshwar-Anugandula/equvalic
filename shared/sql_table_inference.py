"""
Shared SQL/DDL inference guards for analysis and conversion engines.

Prevents SQL reserved words and grammar tokens (e.g. OF, AS) from being
emitted as table names in db2_ddl.json or JPA entity extraction.
"""

from __future__ import annotations

# Tokens that must never be treated as DB2 table names when inferred from IR/SQL text.
_DISALLOWED_INFERRED_TABLE_NAMES = frozenset(
    {
        "OF",
        "AS",
        "ON",
        "OR",
        "AND",
        "TO",
        "BY",
        "IS",
        "IN",
        "AT",
        "NO",
        "SQL",
        "DUAL",
        "SET",
        "FROM",
        "INTO",
        "WHERE",
        "JOIN",
        "LEFT",
        "RIGHT",
        "OUTER",
        "INNER",
        "CROSS",
        "GROUP",
        "ORDER",
        "HAVING",
        "SELECT",
        "UPDATE",
        "INSERT",
        "DELETE",
        "DROP",
        "CREATE",
        "ALTER",
        "TABLE",
        "VIEW",
        "INDEX",
        "VALUES",
        "WHEN",
        "CASE",
        "THEN",
        "ELSE",
        "END",
        "NULL",
        "NOT",
        "LIKE",
        "WITH",
        "FOR",
        "ALL",
        "ANY",
        "SOME",
        "EXISTS",
        "BETWEEN",
        "DISTINCT",
        "UNION",
    }
)


def is_plausible_db2_table_name(name: str) -> bool:
    """
    Return True if ``name`` is safe to treat as an inferred physical table name.

    Filters reserved words, empty/too-short tokens, and non-identifier characters.
    """
    n = (name or "").strip()
    if len(n) < 1:
        return False
    nu = n.upper()
    if nu in _DISALLOWED_INFERRED_TABLE_NAMES:
        return False
    core = nu.replace("_", "")
    if not core.isalnum():
        return False
    return True
