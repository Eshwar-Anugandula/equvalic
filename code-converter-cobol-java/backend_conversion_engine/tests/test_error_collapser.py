"""Unit tests for ErrorCollapser: empty input, unrecognizable errors, known javac formats."""

import hashlib

from core.error_collapser import ErrorCollapser, ErrorGroup, CollapseSummary


collapser = ErrorCollapser()


# ── Req 1.5: empty input returns empty list ──────────────────────────

def test_collapse_empty_input_returns_empty_list():
    assert collapser.collapse([]) == []


# ── Req 1.4: unrecognizable errors get singleton groups ──────────────

def test_unrecognizable_error_gets_singleton_group():
    errors = [{"message": "some random compiler noise"}]
    groups = collapser.collapse(errors)
    assert len(groups) == 1
    assert groups[0].primary_error == errors[0]
    assert groups[0].derivatives == []


def test_two_different_unrecognizable_errors_get_separate_groups():
    errors = [
        {"message": "unknown error alpha"},
        {"message": "unknown error beta"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 2
    # Each is its own singleton group with no derivatives
    for g in groups:
        assert g.derivatives == []


def test_unrecognizable_error_root_symbol_is_sha1_fallback():
    msg = "totally unrecognizable javac output"
    errors = [{"message": msg}]
    groups = collapser.collapse(errors)
    # Fallback key now includes file context (empty here) for disambiguation
    key = msg[:120] + "|"
    expected_hash = hashlib.sha1(key.encode("utf-8")).hexdigest()
    assert groups[0].root_symbol == expected_hash


# ── Req 1.9: "cannot find symbol" extracts symbol name ───────────────

def test_cannot_find_symbol_class():
    errors = [
        {"message": "error: cannot find symbol\n  symbol:   class Foo\n  location: class Bar"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 1
    assert groups[0].root_symbol == "Foo"


def test_cannot_find_symbol_variable():
    errors = [
        {"message": "error: cannot find symbol\n  symbol: variable myVar\n  location: class Baz"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 1
    assert groups[0].root_symbol == "myVar"


def test_cannot_find_symbol_method():
    errors = [
        {"message": "error: cannot find symbol\n  symbol: method doStuff\n  location: class Qux"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 1
    assert groups[0].root_symbol == "doStuff"


def test_multiple_errors_same_symbol_grouped():
    errors = [
        {"message": "error: cannot find symbol\n  symbol: class Foo\n  location: class A"},
        {"message": "error: cannot find symbol\n  symbol: class Foo\n  location: class B"},
        {"message": "error: cannot find symbol\n  symbol: class Foo\n  location: class C"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 1
    assert groups[0].root_symbol == "Foo"
    assert groups[0].primary_error == errors[0]
    assert groups[0].derivatives == [errors[1], errors[2]]


# ── Req 1.10: "package does not exist" extracts package name ─────────

def test_package_does_not_exist():
    errors = [
        {"message": "error: package com.example.util does not exist"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 1
    assert groups[0].root_symbol == "com.example.util"


def test_multiple_errors_same_package_grouped():
    errors = [
        {"message": "error: package org.foo.bar does not exist"},
        {"message": "error: package org.foo.bar does not exist"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 1
    assert groups[0].primary_error == errors[0]
    assert groups[0].derivatives == [errors[1]]


# ── Sorting: groups sorted by derivative count descending ─────────────

def test_groups_sorted_by_derivative_count_descending():
    errors = [
        {"message": "error: package solo.pkg does not exist"},
        {"message": "error: cannot find symbol\n  symbol: class Big\n  location: class X"},
        {"message": "error: cannot find symbol\n  symbol: class Big\n  location: class Y"},
        {"message": "error: cannot find symbol\n  symbol: class Big\n  location: class Z"},
    ]
    groups = collapser.collapse(errors)
    assert len(groups) == 2
    # Big has 2 derivatives, solo.pkg has 0
    assert groups[0].root_symbol == "Big"
    assert len(groups[0].derivatives) == 2
    assert groups[1].root_symbol == "solo.pkg"
    assert len(groups[1].derivatives) == 0


# ── Summary ───────────────────────────────────────────────────────────

def test_summary_on_empty_groups():
    summary = collapser.summary([])
    assert summary.original_count == 0
    assert summary.collapsed_count == 0
    assert summary.root_symbols == {}


def test_summary_counts_correct():
    errors = [
        {"message": "error: cannot find symbol\n  symbol: class A\n  location: class X"},
        {"message": "error: cannot find symbol\n  symbol: class A\n  location: class Y"},
        {"message": "error: package z.z does not exist"},
    ]
    groups = collapser.collapse(errors)
    summary = collapser.summary(groups)
    assert summary.original_count == 3
    assert summary.collapsed_count == 2
    assert summary.root_symbols["A"] == 1
    assert summary.root_symbols["z.z"] == 0
