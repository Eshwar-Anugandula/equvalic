"""
Property-based tests for ErrorCollapser using Hypothesis.

# Feature: repair-engine-v3, Property 1: Collapse Round-Trip
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from core.error_collapser import ErrorCollapser

# ── Strategies ────────────────────────────────────────────────────────

# Java-style identifiers for symbol / class names
_java_ident = st.from_regex(r"[A-Z][a-zA-Z0-9]{0,20}", fullmatch=True)

# Java-style package names  e.g. "com.example.util"
_java_package = st.from_regex(r"[a-z][a-z0-9]{0,8}(\.[a-z][a-z0-9]{0,8}){0,3}", fullmatch=True)

# Location class names for context
_location_class = st.from_regex(r"[A-Z][a-zA-Z0-9]{0,10}", fullmatch=True)


@st.composite
def _cannot_find_symbol_error(draw: st.DrawFn) -> dict:
    """Generate a 'cannot find symbol' javac error dict."""
    kind = draw(st.sampled_from(["class", "variable", "method"]))
    symbol = draw(_java_ident)
    location = draw(_location_class)
    msg = (
        f"error: cannot find symbol\n"
        f"  symbol:   {kind} {symbol}\n"
        f"  location: class {location}"
    )
    return {"message": msg, "file": f"{location}.java", "line": draw(st.integers(1, 500))}


@st.composite
def _package_not_exist_error(draw: st.DrawFn) -> dict:
    """Generate a 'package does not exist' javac error dict."""
    pkg = draw(_java_package)
    return {"message": f"error: package {pkg} does not exist", "line": draw(st.integers(1, 500))}


@st.composite
def _unrecognizable_error(draw: st.DrawFn) -> dict:
    """Generate an error that won't match any known pattern (falls back to SHA-1)."""
    # Avoid accidentally matching the symbol/package regexes
    noise = draw(st.text(min_size=1, max_size=60, alphabet=st.characters(whitelist_categories=("L", "N", "Zs"))))
    return {"message": f"javac noise: {noise}", "line": draw(st.integers(1, 500))}


# Mix of all three error types
_error_dict = st.one_of(
    _cannot_find_symbol_error(),
    _package_not_exist_error(),
    _unrecognizable_error(),
)

_error_list = st.lists(_error_dict, min_size=0, max_size=40)


# ── Property 1: Collapse Round-Trip ──────────────────────────────────
# **Validates: Requirements 1.11**
#
# For any list of compilation error dicts, collapsing via
# ErrorCollapser.collapse() then flattening all primary_error and
# derivatives from every ErrorGroup SHALL produce a set equal to the
# original error list — no errors lost, no errors duplicated.


def _flatten_groups(groups):
    """Flatten ErrorGroups back into a plain list of error dicts."""
    result = []
    for g in groups:
        result.append(g.primary_error)
        result.extend(g.derivatives)
    return result


def _to_comparable(err: dict) -> tuple:
    """Convert an error dict to a hashable tuple for multiset comparison."""
    return tuple(sorted(err.items()))


@given(errors=_error_list)
@settings(max_examples=100)
def test_collapse_round_trip(errors):
    """
    # Feature: repair-engine-v3, Property 1: Collapse Round-Trip

    Collapsing then flattening must produce the exact same multiset of
    errors as the input — no errors lost, no errors duplicated.

    **Validates: Requirements 1.11**
    """
    collapser = ErrorCollapser()
    groups = collapser.collapse(errors)
    flattened = _flatten_groups(groups)

    # Same length (no loss, no duplication)
    assert len(flattened) == len(errors), (
        f"Length mismatch: input={len(errors)}, flattened={len(flattened)}"
    )

    # Same multiset of errors (order may differ due to group sorting)
    original_multiset = sorted(errors, key=lambda e: str(sorted(e.items())))
    flattened_multiset = sorted(flattened, key=lambda e: str(sorted(e.items())))
    assert original_multiset == flattened_multiset, (
        "Multiset mismatch: the flattened errors differ from the original input"
    )


# ── Property 2: Collapse Structural Invariants ───────────────────────
# **Validates: Requirements 1.1, 1.2, 1.3, 1.6**
#
# For any non-empty list of compilation errors, after collapsing:
# - All errors sharing the same extracted root symbol SHALL be in the same ErrorGroup
# - Each group's primary_error SHALL be the first error (by original list order)
#   with that root symbol
# - The returned list of ErrorGroups SHALL be sorted by len(derivatives) descending
# - The CollapseSummary.original_count SHALL equal the input list length, and
#   collapsed_count SHALL equal the number of groups

_nonempty_error_list = st.lists(_error_dict, min_size=1, max_size=40)


@given(errors=_nonempty_error_list)
@settings(max_examples=100)
def test_collapse_structural_invariants(errors):
    """
    # Feature: repair-engine-v3, Property 2: Collapse Structural Invariants

    Verifies grouping, primary selection, sort order, and summary consistency.

    **Validates: Requirements 1.1, 1.2, 1.3, 1.6**
    """
    collapser = ErrorCollapser()
    groups = collapser.collapse(errors)

    # -- Pre-compute expected symbol for each input error --
    error_symbols = [collapser._extract_root_symbol(e) for e in errors]

    # Build a mapping: symbol -> list of errors in original order
    from collections import OrderedDict

    expected_by_symbol: OrderedDict[str, list] = OrderedDict()
    for err, sym in zip(errors, error_symbols):
        expected_by_symbol.setdefault(sym, []).append(err)

    # 1) All errors sharing the same root symbol are in the same group
    group_by_symbol = {}
    for g in groups:
        assert g.root_symbol not in group_by_symbol, (
            f"Duplicate group for symbol {g.root_symbol!r}"
        )
        group_by_symbol[g.root_symbol] = g

    for sym in expected_by_symbol:
        assert sym in group_by_symbol, (
            f"Symbol {sym!r} not found in any group"
        )

    # 2) Each group's primary_error is the first error with that symbol
    for sym, expected_errors in expected_by_symbol.items():
        g = group_by_symbol[sym]
        assert g.primary_error == expected_errors[0], (
            f"Primary error for {sym!r} should be the first occurrence"
        )

    # 3) Groups sorted by len(derivatives) descending
    derivative_counts = [len(g.derivatives) for g in groups]
    assert derivative_counts == sorted(derivative_counts, reverse=True), (
        f"Groups not sorted by derivative count desc: {derivative_counts}"
    )

    # 4) CollapseSummary counts are consistent
    summary = collapser.summary(groups)
    assert summary.original_count == len(errors), (
        f"original_count {summary.original_count} != input length {len(errors)}"
    )
    assert summary.collapsed_count == len(groups), (
        f"collapsed_count {summary.collapsed_count} != group count {len(groups)}"
    )


# ── Property 3: Root Symbol Extraction ────────────────────────────────
# **Validates: Requirements 1.9, 1.10**
#
# For any randomly generated symbol name S, an error message of the form
# "cannot find symbol; symbol: class S; location: ..." SHALL cause
# _extract_root_symbol() to return S.  Similarly, for any randomly
# generated package name P, an error message "package P does not exist"
# SHALL cause _extract_root_symbol() to return P.


@given(
    symbol=_java_ident,
    kind=st.sampled_from(["class", "variable", "method"]),
    location=_location_class,
    line=st.integers(1, 500),
)
@settings(max_examples=100)
def test_extract_root_symbol_from_cannot_find_symbol(symbol, kind, location, line):
    """
    # Feature: repair-engine-v3, Property 3: Root Symbol Extraction

    For any generated symbol name embedded in a 'cannot find symbol' javac
    message, _extract_root_symbol returns that exact symbol name.

    **Validates: Requirements 1.9**
    """
    msg = (
        f"error: cannot find symbol\n"
        f"  symbol:   {kind} {symbol}\n"
        f"  location: class {location}"
    )
    error = {"message": msg, "file": f"{location}.java", "line": line}

    collapser = ErrorCollapser()
    assert collapser._extract_root_symbol(error) == symbol


@given(
    package=_java_package,
    line=st.integers(1, 500),
)
@settings(max_examples=100)
def test_extract_root_symbol_from_package_not_exist(package, line):
    """
    # Feature: repair-engine-v3, Property 3: Root Symbol Extraction

    For any generated package name embedded in a 'package does not exist'
    javac message, _extract_root_symbol returns that exact package name.

    **Validates: Requirements 1.10**
    """
    msg = f"error: package {package} does not exist"
    error = {"message": msg, "line": line}

    collapser = ErrorCollapser()
    assert collapser._extract_root_symbol(error) == package
