"""Maven resolution helpers (local-first)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.docker_maven import check_local_maven, resolve_maven_command


def test_resolve_maven_returns_string_or_none():
    exe = resolve_maven_command()
    assert exe is None or isinstance(exe, str)
    if exe:
        assert os.path.basename(exe).replace(".cmd", "") == "mvn" or "mvn" in exe


def test_check_local_maven_matches_resolve_when_available():
    exe = resolve_maven_command()
    ok = check_local_maven()
    if exe is None:
        assert ok is False
    else:
        assert ok is True
