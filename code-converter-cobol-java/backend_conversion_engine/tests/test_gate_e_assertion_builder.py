"""Unit tests for Gate E summary alignment helpers."""

from core.gate_e_assertion_builder import (
    build_gate_e_alignment_terms,
    java_string_literal,
    merged_summary_text,
    public_method_names_from_java,
    summary_terms_for_api_alignment,
)


def test_merged_summary_text_concatenates_fields():
    ps = {
        "purpose": "Process accounts.",
        "overview": "Batch nightly.",
        "methods": {"P1": "Does work."},
    }
    t = merged_summary_text(ps)
    assert "Process accounts" in t
    assert "Batch nightly" in t
    assert "Does work" in t


def test_public_method_names_from_java():
    java = """
    package x;
    public class Foo {
        public void runMain() {}
        public static String helper() { return ""; }
    }
    """
    names = public_method_names_from_java(java)
    assert "runMain" in names
    assert "helper" in names


def test_summary_terms_for_api_alignment_filters_stop_words():
    summary = "The customer account balance must be validated carefully"
    methods = ["validateCustomerAccount", "getBalance"]
    terms = summary_terms_for_api_alignment(summary, methods, max_terms=8)
    assert "customer" in terms or "account" in terms or "balance" in terms or "validate" in terms


def test_build_gate_e_alignment_terms_only_when_substrings_match():
    java = """
    public class PayService {
        public void processPayment() {}
    }
    """
    ps = {"overview": "This service processes payment and ledger entries"}
    terms = build_gate_e_alignment_terms(ps, java, max_terms=8)
    assert "payment" in terms  # matches processPayment


def test_java_string_literal_escapes():
    assert java_string_literal('a"b') == '"a\\"b"'
    assert java_string_literal("a\\b") == '"a\\\\b"'


def test_build_gate_e_empty_summary():
    java = "public class X { public void foo() {} }"
    assert build_gate_e_alignment_terms(None, java, max_terms=8) == []
    assert build_gate_e_alignment_terms({}, java, max_terms=8) == []
