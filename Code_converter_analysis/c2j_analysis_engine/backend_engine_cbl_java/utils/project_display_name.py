"""
Normalize project identifier to a human-readable display name.
Used by Project Overview, Project DNA, and any API that returns project_name.
"""


def normalize_project_display_name(raw: str) -> str:
    """
    Return a human-readable project name by stripping trailing _<id> suffix.
    e.g. 'test1_34676b75' -> 'test1', 'test1_393df018' -> 'test1'.
    If raw is a UUID (contains dashes, no underscore), returns 'Project' so callers
    should pass directory name or stored name when available.
    """
    if not raw or not isinstance(raw, str):
        return raw or "Project"
    s = raw.strip()
    if "_" in s:
        parts = s.rsplit("_", 1)
        if len(parts) == 2:
            suffix = parts[1]
            if 6 <= len(suffix) <= 12 and all(
                c in "0123456789abcdefABCDEF" for c in suffix
            ):
                s = parts[0]
    # If it looks like a UUID (has dashes), don't use as display name
    if "-" in s and len(s) > 15:
        return "Project"
    return s.replace("_", " ").replace("-", " ").strip() or raw
