"""
Property-based test P14: PathResolver normalization.

Generate random paths with mixed separators using hypothesis;
verify absolute OS-native output and idempotence.

**Validates: Requirements 8.1, 8.2, 8.5**
"""

import os
from pathlib import Path

from hypothesis import given, settings, assume
from hypothesis import strategies as st

from shared.path_resolver import PathResolver


# --- Strategies ---

# Strategy for path segment components (no separators inside segments)
_path_segment = st.text(
    alphabet=st.sampled_from("abcdefghijklmnopqrstuvwxyz0123456789_-."),
    min_size=1,
    max_size=15,
).filter(lambda s: s not in (".", "..") and not s.startswith("."))

# Strategy for separator characters
_separator = st.sampled_from(["/", "\\"])


@st.composite
def mixed_separator_path(draw):
    """Generate a path string with random segments joined by mixed separators."""
    num_segments = draw(st.integers(min_value=1, max_value=6))
    segments = [draw(_path_segment) for _ in range(num_segments)]
    # Join segments with randomly chosen separators
    parts = [segments[0]]
    for seg in segments[1:]:
        sep = draw(_separator)
        parts.append(sep)
        parts.append(seg)
    return "".join(parts)


# --- Property Tests ---


class TestPathResolverNormalization:
    """P14: PathResolver normalization property tests."""

    @given(path_str=mixed_separator_path())
    @settings(max_examples=100)
    def test_normalize_returns_absolute_path(self, path_str):
        """
        **Validates: Requirements 8.1, 8.2**

        normalize() always returns an absolute path regardless of input.
        """
        result = PathResolver.normalize(Path(path_str))
        assert result.is_absolute(), (
            f"normalize({path_str!r}) returned non-absolute path: {result}"
        )

    @given(path_str=mixed_separator_path())
    @settings(max_examples=100)
    def test_normalize_is_idempotent(self, path_str):
        """
        **Validates: Requirements 8.2**

        Applying normalize twice yields the same result as applying it once:
        normalize(normalize(p)) == normalize(p)
        """
        first = PathResolver.normalize(Path(path_str))
        second = PathResolver.normalize(first)
        assert first == second, (
            f"Not idempotent for {path_str!r}: "
            f"first={first}, second={second}"
        )

    @given(path_str=mixed_separator_path())
    @settings(max_examples=100)
    def test_normalize_no_mixed_separators(self, path_str):
        """
        **Validates: Requirements 8.5**

        The output of normalize() contains only the OS-native separator,
        never a mix of forward and back slashes.
        """
        result = PathResolver.normalize(Path(path_str))
        result_str = str(result)

        if os.sep == "\\":
            # On Windows, forward slashes should not appear
            assert "/" not in result_str, (
                f"normalize({path_str!r}) contains '/' on Windows: {result_str}"
            )
        else:
            # On Unix, backslashes should not appear
            assert "\\" not in result_str, (
                f"normalize({path_str!r}) contains '\\' on Unix: {result_str}"
            )
