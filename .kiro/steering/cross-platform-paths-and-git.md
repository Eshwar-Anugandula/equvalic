---
inclusion: always
---

# Cross-platform paths and Git-safe filenames

The repo may be cloned on **Windows** and **macOS/Linux**. Filenames and paths must work everywhere Git checks out.

## Never use as a filename or path segment

- **Windows drive paths** embedded in a name, e.g. `C:\...` or `C:/...` — macOS can create a single file with a literal `:` in the name; **Git cannot check that out on Windows** (`invalid path`).
- Characters that are invalid or problematic on Windows: `\`, `:`, `<`, `>`, `"`, `|`, `?`, `*` (and avoid trailing spaces or dots).

## When writing files in code (Python or any language)

- Build paths with **`pathlib`** (or equivalent) from a **project-relative root** or `Path.cwd()`, not by concatenating a full machine path from config unless it is normalized and validated.
- Do **not** pass a string that looks like `C:\folder\file.py` as a **basename** or single path component — that becomes one illegal filename on Unix and breaks Windows checkout when committed.
- Prefer **relative** output paths in configs and generators (e.g. `tests/foo.py` under the repo root), not absolute paths from another OS.

## Before committing

- If a teammate uses Windows, avoid committing files whose names contain `:` or `\` as part of a “path-like” string.

## Quick check

If a path string contains `C:` or starts with a drive letter pattern, it is almost certainly wrong for a repo-relative artifact name.
